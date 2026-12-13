def connection():
    import psycopg

    return psycopg.connect(connect_timeout=5)
