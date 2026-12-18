"""Single entry point:  uvicorn main:app --reload"""
from api.app import create_app

app = create_app()
