def create_order(db, order_id: str) -> None:
    db.execute("INSERT INTO orders (id) VALUES (?) ON CONFLICT (id) DO NOTHING", (order_id,))
