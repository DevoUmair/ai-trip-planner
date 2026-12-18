from fastapi import APIRouter, Request

router = APIRouter(tags=["brand"])


@router.get("/brand")
def brand(request: Request):
    """Public, non-sensitive: lets the UI render the configured brand."""
    s = request.app.state.settings
    return {"name": s.brand_name, "company": s.brand_company, "tagline": s.brand_tagline, "whatsapp": s.brand_whatsapp}
