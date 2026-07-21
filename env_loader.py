import os
from dotenv import load_dotenv


def load_app_env() -> None:
    dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
    load_dotenv(dotenv_path=dotenv_path, override=False)


load_app_env()
