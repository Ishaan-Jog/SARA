from sqlalchemy.orm import Session
from . import models, schemas

def get_all_items(db: Session, skip: int = 0, limit: int = 10):
    return db.query(models.Item).offset(skip).limit(limit).all()

def get_item(db: Session, id: int):
    return db.query(models.Item).filter(models.Item.id == id).first()

def create_item(db: Session, payload: schemas.ItemCreate):
    item = models.Item(**payload.model_dump(mode='json'))
    db.add(item)
    db.commit()
    db.refresh(item)
    return item

def update_item(db: Session, id: int, payload: schemas.ItemUpdate):
    item = db.query(models.Item).filter(models.Item.id == id).first()
    if item:
        item.title = payload.title
        item.description = payload.description
        item.status = payload.status.value
        db.commit()
        db.refresh(item)
    return item

def delete_item(db: Session, id: int):
    item = db.query(models.Item).filter(models.Item.id == id).first()
    if item:
        db.delete(item)
        db.commit()
    return item

def delete_all_items(db: Session):
    db.query(models.Item).delete()
    db.commit()
