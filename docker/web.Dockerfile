FROM node:22-bookworm-slim AS assets
WORKDIR /app
COPY backend-laravel/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --fetch-retries=4 --fetch-retry-mintimeout=10000 --fetch-retry-maxtimeout=60000 --maxsockets=5
COPY backend-laravel/ ./
RUN npm run build

FROM php:8.4-apache-bookworm AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends libpq-dev libzip-dev libonig-dev libxml2-dev libpng-dev libjpeg-dev libfreetype6-dev unzip curl \
    && docker-php-ext-configure gd --with-freetype --with-jpeg \
    && docker-php-ext-install -j$(nproc) pdo_pgsql mbstring zip gd dom bcmath pcntl \
    && a2enmod rewrite && rm -rf /var/lib/apt/lists/*
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer
WORKDIR /var/www/html
COPY backend-laravel/ ./
COPY --from=assets /app/public/build ./public/build
ARG COMPOSER_DEV_FLAG=--no-dev
RUN composer install $COMPOSER_DEV_FLAG --no-interaction --prefer-dist --optimize-autoloader --no-scripts \
    && mkdir -p storage/app/private storage/framework/cache/data storage/framework/sessions storage/framework/views storage/logs bootstrap/cache \
    && php artisan package:discover --ansi \
    && chown -R www-data:www-data storage bootstrap/cache
COPY docker/apache.conf /etc/apache2/sites-available/000-default.conf
COPY docker/uploads.ini /usr/local/etc/php/conf.d/uploads.ini
USER root
