import pandas as pd
from selenium import webdriver
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import time
import traceback
import os
import re
from pathlib import Path
import shutil
from selenium.webdriver.common.action_chains import ActionChains
from bs4 import BeautifulSoup
import requests
from webdriver_manager.firefox import GeckoDriverManager
import threading
from queue import Queue
from datetime import datetime
import tempfile

# API Endpoint for HTML washing
HTML_WASHER_API = (
    "https://api.htmlwasher.com/public/html-processing/process-html-by-text"
)
HTML_WASHER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br, zstd",
    "Referer": "https://www.htmlwasher.com/",
    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
    "Origin": "https://www.htmlwasher.com",
    "Connection": "keep-alive",
}

# Path to the styles.css file (assuming it's in the same directory as the script)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSS_FILE_PATH = os.path.join(SCRIPT_DIR, "styles.css")

# Different user agents to rotate through
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:136.0) Gecko/20100101 Firefox/136.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:135.0) Gecko/20100101 Firefox/135.0",
    "Mozilla/5.0 (X11; Linux x86_64; rv:136.0) Gecko/20100101 Firefox/136.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
]


def initialize_firefox(worker_id, gecko_path, user_agent=None):
    """Set up and return configured Firefox WebDriver."""
    # Stagger thread initialization to avoid race conditions
    delay = worker_id * 3
    print(f"[Worker {worker_id}] Waiting {delay}s before initialization...")
    time.sleep(delay)

    # Create a unique temporary profile for each worker
    temp_profile = tempfile.mkdtemp(prefix=f"firefox_worker_{worker_id}_")
    print(f"[Worker {worker_id}] Created temp profile: {temp_profile}")

    options = webdriver.FirefoxOptions()

    # Use the temporary profile directory
    options.add_argument(f"-profile {temp_profile}")

    # User agent (rotate through different ones)
    if user_agent is None:
        user_agent = USER_AGENTS[0]
    options.set_preference("general.useragent.override", user_agent)

    # Language preferences
    options.set_preference("intl.accept_languages", "en-US,en")

    print(f"[Worker {worker_id}] Creating Firefox WebDriver...")
    try:
        service = Service(gecko_path)
        driver = webdriver.Firefox(service=service, options=options)
        print(f"[Worker {worker_id}] Firefox WebDriver created successfully")
    except Exception as e:
        print(f"[Worker {worker_id}] Error creating WebDriver: {e}")
        traceback.print_exc()
        # Cleanup temp profile
        try:
            shutil.rmtree(temp_profile, ignore_errors=True)
        except:
            pass
        raise

    # Store temp profile path on driver for cleanup later
    driver._temp_profile = temp_profile

    # Add the cookie after initializing the driver
    print(f"[Worker {worker_id}] Navigating to webpilot.ai...")
    try:
        driver.set_page_load_timeout(30)
        driver.get("https://www.webpilot.ai")
        print(f"[Worker {worker_id}] Navigation successful, current URL: {driver.current_url}")
    except Exception as e:
        print(f"[Worker {worker_id}] Error during navigation: {e}")
        traceback.print_exc()
        # Try once more
        try:
            driver.get("https://www.webpilot.ai")
        except Exception as e2:
            print(f"[Worker {worker_id}] Second navigation attempt failed: {e2}")

    time.sleep(2)

    # Add the cookie
    print(f"[Worker {worker_id}] Adding cookie...")
    try:
        cookie = {
            "domain": "www.webpilot.ai",
            "name": "g_state",
            "value": '{"i_l":0}',
            "path": "/",
            "secure": False,
            "httpOnly": False,
        }
        driver.add_cookie(cookie)
        print(f"[Worker {worker_id}] ✓ Cookie added")
    except Exception as e:
        print(f"[Worker {worker_id}] Warning: Could not add cookie: {e}")

    print(f"[Worker {worker_id}] ✓ Ready for extraction")

    return driver


def perform_search(driver, search_query, wait_time):
    """Perform a search on the platform."""
    try:
        print(f"Performing search for: {search_query[:50]}...")
        print(f"Current URL: {driver.current_url}")
        driver.get("https://www.webpilot.ai/home?mode=search&lang=en-US")
        print(f"Navigated to search page: {driver.current_url}")

        # Wait for the input box to appear
        print(f"Waiting for search input box...")
        search_input = WebDriverWait(driver, 15).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "textarea.ant-input.css-lqrz2r")
            )
        )
        print(f"Search input found, entering query...")
        search_input.clear()
        search_input.send_keys(search_query)

        # Submit the search
        print(f"Finding submit button...")
        submit_button = driver.find_element(By.CLASS_NAME, "_submit-input_1pgs0_33")
        print(f"Submit button found, clicking...")
        submit_button.click()
        print(f"Search query submitted. Waiting {wait_time} seconds for results...")

        # Wait for the search results to load - consolidated wait time
        time.sleep(wait_time)
    except Exception as e:
        print(f"Error performing search: {e}")
        traceback.print_exc()


def preprocess_html_content(html_content):
    """
    Preprocess HTML to handle unwrapped text and convert <pre><code> tags to <p> tags.
    """
    # Replace <pre><code> and </code></pre> tags with <p> and </p>
    html_content = html_content.replace("<pre><code>", "<p>")
    html_content = html_content.replace("</code></pre>", "</p>")

    # Replace any standalone <pre> or <code> tags
    html_content = re.sub(
        r"<pre>(.*?)</pre>", r"<p>\1</p>", html_content, flags=re.DOTALL
    )
    html_content = re.sub(
        r"<code>(.*?)</code>", r"<p>\1</p>", html_content, flags=re.DOTALL
    )
    
    return html_content


def extract_search_results(driver):
    """Extract entire body content from search results page."""
    try:
        print("Extracting search results...")
        # Simply extract the entire body content of the page
        body_element = driver.find_element(By.TAG_NAME, "body")
        html_content = body_element.get_attribute("outerHTML")
        
        # Preprocess the HTML content to handle <pre><code> tags
        html_content = preprocess_html_content(html_content)

        print("Page content extracted and preprocessed successfully.")
        return html_content

    except Exception as e:
        print(f"Error extracting search results: {e}")
        return None


def copy_css_to_output(output_dir):
    """Copy the styles.css file to the output directory."""
    try:
        if os.path.exists(CSS_FILE_PATH):
            dest_path = os.path.join(output_dir, "styles.css")
            shutil.copy2(CSS_FILE_PATH, dest_path)
            print(f"CSS file copied to {dest_path}")
            return True
        else:
            print(f"Warning: CSS file not found at {CSS_FILE_PATH}")
            return False
    except Exception as e:
        print(f"Error copying CSS file: {e}")
        return False


def format_html(html_content):
    """Format HTML according to the specified requirements."""
    try:
        print("Formatting HTML content...")
        
        # First preprocess the content to handle any remaining <pre><code> tags
        html_content = preprocess_html_content(html_content)
        
        soup = BeautifulSoup(html_content, "html.parser")

        # Get the body element
        body = soup.body
        if not body:
            print("Error: Cannot find body element in HTML content")
            return html_content

        # --- REMOVE 'SEARCH WITH' SECTION AND ALL FOLLOWING CONTENT ---
        # Reason: The 'SEARCH WITH' section and everything after it is not part of the product description and should be excluded from the output.
        search_with_tag = None
        for tag in body.find_all(['h4', 'h3', 'p']):
            if tag.get_text(strip=True).upper() == 'SEARCH WITH':
                search_with_tag = tag
                break
        if search_with_tag:
            # Remove this tag and all following siblings
            next_tag = search_with_tag
            while next_tag:
                to_remove = next_tag
                next_tag = next_tag.next_sibling
                if hasattr(to_remove, 'decompose'):
                    to_remove.decompose()

        # Find the first paragraph which contains the main content
        first_content_para = body.find("p", recursive=False)
        if not first_content_para:
            print("Error: Cannot find main content paragraph")
            return html_content

        # 1. Add "Why We Like It So Much" heading
        title_heading = soup.new_tag("h2")
        title_heading.string = "Why We Like It So Much"
        body.insert(0, title_heading)

        # 2. Split the main paragraph into smaller paragraphs (70 words max)
        main_content = first_content_para.get_text()
        first_content_para.decompose()  # Remove the original paragraph

        # Split by sentences and then group into paragraphs of max 70 words
        sentences = re.split(r"(?<=[.!?])\s+", main_content)
        current_para = []
        word_count = 0
        paragraphs = []

        for sentence in sentences:
            sentence_words = len(sentence.split())
            if word_count + sentence_words > 70 and word_count > 0:
                # Create a new paragraph with accumulated sentences
                paragraphs.append(" ".join(current_para))
                current_para = [sentence]
                word_count = sentence_words
            else:
                current_para.append(sentence)
                word_count += sentence_words

        # Add any remaining sentences
        if current_para:
            paragraphs.append(" ".join(current_para))

        # Insert the new paragraphs after the title
        for para_text in paragraphs:
            new_para = soup.new_tag("p")
            new_para.string = para_text
            body.append(new_para)

        # Find "KEY POINTS" and convert to h2
        key_points_para = None
        for p in body.find_all("p", recursive=False):
            if p.get_text().strip() == "KEY POINTS":
                key_points_para = p
                break

        if key_points_para:
            h2_key_points = soup.new_tag("h2")
            h2_key_points.string = "KEY POINTS"
            key_points_para.replace_with(h2_key_points)

        # Find all question paragraphs and convert to h3
        # Questions are paragraphs that end with a question mark
        question_paras = []
        for p in body.find_all("p", recursive=False):
            text = p.get_text().strip()
            if text.endswith("?"):
                question_paras.append(p)

        for question_para in question_paras:
            h3_question = soup.new_tag("h3")
            h3_question.string = question_para.get_text()
            question_para.replace_with(h3_question)

        # Find section headings (all caps single words like "PERFORMANCE", "INSTALLATION", etc.) and convert to h4
        section_heading_pattern = re.compile(
            r"^[A-Z\s]+$"
        )  # Pattern for all uppercase text
        section_paras = []

        for p in body.find_all("p", recursive=False):
            text = p.get_text().strip()
            # Check if paragraph contains all uppercase text and is reasonably short (section heading)
            if section_heading_pattern.match(text) and len(text.split()) <= 3:
                section_paras.append(p)

        for section_para in section_paras:
            h4_section = soup.new_tag("h4")
            h4_section.string = section_para.get_text()
            section_para.replace_with(h4_section)

        # Process each key point section
        # A key point section starts with a question (h3) and ends before the next question
        h3_elements = body.find_all("h3")
        for i, h3 in enumerate(h3_elements):
            # Find all elements until the next h3 or the end
            current = h3.next_sibling
            section_elements = []

            while current and (
                i == len(h3_elements) - 1 or current != h3_elements[i + 1]
            ):
                if current.name:  # Skip NavigableString objects
                    section_elements.append(current)
                next_element = current.next_sibling
                current = next_element

            # Find any h3 tags in this section and convert to h4
            # (this handles existing h3s that aren't questions)
            for element in section_elements:
                if element.name == "h3":
                    h4_tag = soup.new_tag("h4")
                    h4_tag.string = element.get_text()
                    element.replace_with(h4_tag)

            # Find the last paragraph in this section and add blue class to its last sentence
            paragraphs = [
                el
                for el in section_elements
                if el.name == "p" and el.get_text().strip()
            ]
            if paragraphs:
                last_para = paragraphs[-1]
                text = last_para.get_text()

                # Split by sentences
                sentences = re.split(r"(?<=[.!?])\s+", text)
                if sentences:
                    if len(sentences) > 1:
                        # Keep all sentences except the last one in the original paragraph
                        last_para.string = " ".join(sentences[:-1])

                        # Create a new paragraph with the blue class for the last sentence
                        blue_para = soup.new_tag("p", attrs={"class": "blue"})
                        blue_para.string = sentences[-1]
                        last_para.insert_after(blue_para)
                    else:
                        # If there's only one sentence, just add the blue class
                        last_para["class"] = "blue"

        # Return the formatted HTML
        return str(soup)

    except Exception as e:
        print(f"Error formatting HTML: {e}")
        traceback.print_exc()
        return html_content  # Return original content if formatting fails


def clean_html(html_content):
    """Clean HTML content with steps: wash, remove images, trim, format."""
    try:
        print("Cleaning HTML content...")

        # 1. Clean HTML using HTML Washer API
        try:
            print("Step 1: Washing HTML with HTML Washer API...")
            data = {"Html": html_content}
            response = requests.post(
                HTML_WASHER_API, headers=HTML_WASHER_HEADERS, data=data
            )

            if response.status_code == 200:
                response_json = response.json()
                html_content = response_json.get("result", "")
                print("HTML successfully cleaned with HTML Washer API")
            else:
                print(f"Error with HTML Washer API: {response.status_code}")
                # Continue with original content if API fails
        except Exception as api_err:
            print(f"Error using HTML Washer API: {api_err}")
            # Continue with original content if API call fails

        # 2. Remove images using BeautifulSoup
        print("Step 2: Removing images...")
        soup = BeautifulSoup(html_content, "html.parser")
        images = soup.find_all("img")
        for img in images:
            img.decompose()
        html_str = str(soup)

        # 3. Trim content before "ANSWER" marker
        print("Step 3: Trimming content before ANSWER marker...")
        answer_marker_index = html_str.find("<p>ANSWER</p>")

        if answer_marker_index != -1:
            # Find the next paragraph tag after "ANSWER" which contains the actual content
            content_start = html_str.find(
                "<p>", answer_marker_index + len("<p>ANSWER</p>")
            )
            if content_start != -1:
                # Keep only content from the actual answer onwards
                html_str = html_str[content_start:]
                print("Successfully trimmed content before the ANSWER marker")
            else:
                print("Could not find content after ANSWER marker")
        else:
            print("ANSWER marker not found in HTML content")

        # 4. Format with proper HTML structure and link to CSS
        print("Step 4: Formatting with proper HTML structure...")
        formatted_html = f"""<!DOCTYPE html>
<html>
<head>
  <meta http-equiv="Content-Type" content="text/html; charset=utf-8">
  <title>Product Description</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
{html_str}
</body>
</html>"""

        # 5. Apply custom formatting
        print("Step 5: Applying custom formatting...")
        final_html = format_html(formatted_html)

        return final_html

    except Exception as e:
        print(f"Error cleaning HTML: {e}")
        return html_content  # Return original content if cleaning fails


def save_html(html_content, filename):
    """Save HTML content to a file."""
    try:
        with open(filename, "w", encoding="utf-8") as f:
            f.write(html_content)
        print(f"HTML content saved to {filename}")
    except Exception as e:
        print(f"Error saving HTML file: {e}")


def worker(worker_id, task_queue, output_dir, wait_time, gecko_path):
    """Worker thread that processes extraction tasks."""
    user_agent = USER_AGENTS[worker_id % len(USER_AGENTS)]
    print(f"[Worker {worker_id}] Starting with user-agent: {user_agent[:50]}...")

    driver = initialize_firefox(worker_id=worker_id, gecko_path=gecko_path, user_agent=user_agent)

    try:
        while True:
            # Get task from queue
            task = task_queue.get()

            if task is None:  # Poison pill
                break

            model, brand, index, total = task

            try:
                print(
                    f"[Worker {worker_id}] Processing "
                    f"({index}/{total}): {brand} {model}"
                )

                # Construct search query
                fixed_phrase = (
                    "Answering in English, please provide a complete, "
                    "exhaustive product description that includes features, "
                    "specifications, and any other descriptive information "
                    "you can find on the "
                )
                search_query = f"{fixed_phrase}{brand} {model}"

                # Perform search and extract
                perform_search(driver, search_query, wait_time)
                html_content = extract_search_results(driver)

                if html_content:
                    cleaned_html = clean_html(html_content)
                    output_file = os.path.join(output_dir, f"{model}.HTML")
                    save_html(cleaned_html, output_file)
                    print(
                        f"[Worker {worker_id}] ✓ Saved {model} "
                        f"({os.path.getsize(output_file)} bytes)"
                    )
                else:
                    print(f"[Worker {worker_id}] ✗ Failed to extract {model}")

            except Exception as e:
                print(f"[Worker {worker_id}] ✗ Error processing {model}: {e}")
                traceback.print_exc()

            finally:
                task_queue.task_done()

    finally:
        driver.quit()
        # Cleanup temp profile
        if hasattr(driver, '_temp_profile'):
            try:
                shutil.rmtree(driver._temp_profile, ignore_errors=True)
                print(f"[Worker {worker_id}] Cleaned up temp profile")
            except:
                pass
        print(f"[Worker {worker_id}] Closed")


def main():
    """Main entry point with parallel processing."""
    # Configuration
    excel_file = "last.xlsx"
    output_dir = "output_html"
    wait_time = 10
    num_workers = 3  # Number of parallel webdrivers

    # Parse arguments if provided
    import sys
    if len(sys.argv) > 1:
        excel_file = sys.argv[1]
    if len(sys.argv) > 2:
        output_dir = sys.argv[2]
    if len(sys.argv) > 3:
        wait_time = int(sys.argv[3])
    if len(sys.argv) > 4:
        num_workers = int(sys.argv[4])

    # Validate Excel file
    if not os.path.exists(excel_file):
        print(f"Error: Excel file not found at {excel_file}")
        return

    # Create output directory
    os.makedirs(output_dir, exist_ok=True)

    # Copy CSS file
    copy_css_to_output(output_dir)

    print(f"\n{'='*60}")
    print(f"WebPilot Extractor - Parallel Mode")
    print(f"{'='*60}")
    print(f"Excel file: {excel_file}")
    print(f"Output dir: {output_dir}")
    print(f"Wait time: {wait_time} seconds")
    print(f"Workers: {num_workers}")
    print(f"Start time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*60}\n")

    try:
        # Install geckodriver once before spawning workers
        print(f"Installing geckodriver...")
        gecko_path = GeckoDriverManager().install()
        print(f"Geckodriver ready: {gecko_path}\n")

        # Load Excel
        print(f"Loading Excel file...")
        df = pd.read_excel(excel_file, usecols=["model", "brand"])
        print(f"Found {len(df)} products to process.\n")

        # Create queues
        task_queue = Queue()

        # Start worker threads
        threads = []
        for i in range(num_workers):
            t = threading.Thread(
                target=worker,
                args=(i, task_queue, output_dir, wait_time, gecko_path),
                daemon=False
            )
            t.start()
            threads.append(t)

        # Queue all tasks
        for index, row in df.iterrows():
            task_queue.put((row["model"], row["brand"], index + 1, len(df)))

        # Add poison pills to signal workers to exit
        for _ in range(num_workers):
            task_queue.put(None)

        # Wait for all tasks
        task_queue.join()

        # Wait for threads to finish
        for t in threads:
            t.join()

        print(f"\n{'='*60}")
        print(f"✓ All {len(df)} products processed successfully!")
        print(f"End time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*60}\n")

    except Exception as e:
        print(f"Error in extraction: {str(e)}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
