def create_order(db, order_id: str) -> None:
    db.execute("INSERT INTO orders (id) VALUES (?)", (order_id,))
