from project.dbforapi import Person, Post
from project.schemas import PU
from project.CRUD import get_post
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends, HTTPException
from project.token.verify import get_db



router = APIRouter(prefix="/posts", tags=["Для всех"])


@router.get("/all_posts", tags=["Для всех"])
def get_posts(db: Session = Depends(get_db)):
    posts = get_post(db)
    return {f"posts: {posts}"}


# для просмотра постов одного пользователя
@router.post("/get_user_post", tags=["Для всех"])
def get_user_post(data: PU, db: Session = Depends(get_db)):
    user = db.query(Person).filter(Person.email == data.author_email).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    posts = db.query(Post.post_content).filter(Post.user_id == user.user_id).all()
    result_post = []
    for post in posts:
        result_post.append(post[0])
    return f"Автор: {data.author_email} контент: {result_post}"