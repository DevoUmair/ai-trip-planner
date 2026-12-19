"""Production wiring: real LLMs and real tools."""
from agent.travel.service import PlannerService
from agent.travel.state import Deps
from config.settings import Settings
from memory.store import UserStore
from tools.current_weather_tool import make_current_weather
from tools.flight_search_tool import make_flight_search
from tools.image_search_tool import make_image_search
from tools.serpapi_tool import make_hotel_search
from tools.web_search_tool import make_web_search
from utils.llm_client import get_llm


def default_service(settings: Settings, store: UserStore) -> PlannerService:
    deps = Deps(settings=settings, llm=get_llm(settings), judge_llm=get_llm(settings, judge=True), store=store,
                flight_search=make_flight_search(settings), web_search=make_web_search(settings),
                current_weather=make_current_weather(settings), image_search=make_image_search(settings),
                hotel_search=make_hotel_search(settings))
    return PlannerService(deps)
