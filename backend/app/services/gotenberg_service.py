import httpx
from app.config import settings


async def convert_pptx_to_pdf(pptx_bytes: bytes, filename: str) -> bytes | None:
    """Send PPTX to Gotenberg, return PDF bytes or None on failure."""
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.gotenberg_url}/forms/libreoffice/convert",
                files={"files": (filename, pptx_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
            )
            if response.status_code == 200:
                return response.content
            print(f"[GOTENBERG] conversion failed: {response.status_code} {response.text[:200]}", flush=True)
    except Exception as e:
        print(f"[GOTENBERG] error: {e}", flush=True)
    return None
