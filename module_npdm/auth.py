import re, asyncio
from .config import TARGET_URL, LOGIN_ID, PASSWORD

async def agree_if_needed(page):
    try:
        await page.wait_for_load_state("domcontentloaded", timeout=5000)
    except:
        pass

    candidates = [
        page.locator('a[href*="fnAgree"]'),
        page.locator('a:has-text("동의")'),
        page.get_by_role("link", name=re.compile(r"\s*동의\s*")),
        page.locator('//a[contains(normalize-space(.), "동의")]'),
    ]

    async def try_click(loc):
        try:
            await loc.first.wait_for(state="visible", timeout=2000)
            await loc.first.scroll_into_view_if_needed()
            await loc.first.click()
            await page.wait_for_load_state("networkidle")
            return True
        except Exception:
            return False

    for loc in candidates:
        if await try_click(loc):
            return True

    for frame in page.frames:
        if frame is page.main_frame:
            continue
        f_candidates = [
            frame.locator('a[href*="fnAgree"]'),
            frame.locator('a:has-text("동의")'),
            frame.get_by_role("link", name=re.compile(r"\s*동의\s*")),
            frame.locator('//a[contains(normalize-space(.), "동의")]'),
        ]
        for loc in f_candidates:
            try:
                await loc.first.wait_for(state="visible", timeout=1000)
                await loc.first.scroll_into_view_if_needed()
                await loc.first.click()
                await page.wait_for_load_state("networkidle")
                return True
            except Exception:
                pass

    try:
        await page.evaluate("window.fnAgree && window.fnAgree()")
        await page.wait_for_load_state("networkidle")
        return True
    except Exception:
        pass
    return False

async def ensure_login_and_save_session(page):
    await page.goto(TARGET_URL, wait_until="domcontentloaded")
    await agree_if_needed(page)

    id_input = page.get_by_role("textbox", name="USER ID")
    if await id_input.count() == 0:
        print("Already Logged In or No LogIn space")
        return

    id_box = id_input.first
    await id_box.fill(LOGIN_ID)
    await id_box.press("Tab")
    await page.get_by_role("textbox", name=re.compile(r"^PASSWORD$", re.I)).fill(PASSWORD)

    otp_input = page.get_by_role("textbox", name="OTP PASSWORD")
    if await otp_input.count() > 0:
        otp = input("OTP 코드를 입력하세요: ")
        await page.get_by_role("textbox", name="OTP PASSWORD").fill(otp)

    await page.get_by_role("button", name="Login").click()
    await page.wait_for_load_state("networkidle")
    await asyncio.sleep(1)
