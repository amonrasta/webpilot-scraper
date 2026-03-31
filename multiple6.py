import pytest
import time
import os
import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from bs4 import BeautifulSoup
import requests
import re
import shutil

# Configuration
EXCEL_FILE = "last.xlsx"
OUTPUT_DIR = "output_html"
WAIT_TIME = 60 # seconds to wait for results - longer to avoid detection

# API Endpoint for HTML washing
HTML_WASHER_API = "https://api.htmlwasher.com/public/html-processing/process-html-by-text"
HTML_WASHER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.5",
    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
    "Origin": "https://www.htmlwasher.com",
}

# CSS file path
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CSS_FILE_PATH = os.path.join(SCRIPT_DIR, "styles.css")


@pytest.fixture(scope="session")
def setup_output_dir():
    """Setup output directory once for all tests"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Copy CSS file
    if os.path.exists(CSS_FILE_PATH):
        dest_path = os.path.join(OUTPUT_DIR, "styles.css")
        shutil.copy2(CSS_FILE_PATH, dest_path)
        print(f"CSS file copied to {dest_path}")
    
    yield OUTPUT_DIR


@pytest.fixture(scope="session")
def driver(worker_id):
    """Setup Chrome WebDriver - one per worker, stays open for all tests"""
    options = webdriver.ChromeOptions()
    
    # Make it look less like automation
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    options.add_argument("--disable-blink-features=AutomationControlled")
    
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(30)
    
    # Remove webdriver property
    driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    
    print(f"\n[{worker_id}] Browser opened and ready")
    
    yield driver
    
    # Quit only when all tests in this worker are finished
    print(f"\n[{worker_id}] All tests complete, closing browser")
    driver.quit()


@pytest.fixture(scope="session")
def worker_id(request):
    """Get the worker ID for this test session"""
    if hasattr(request.config, 'workerinput'):
        return request.config.workerinput['workerid']
    return 'master'


def sanitize_filename(filename):
    """Remove invalid characters from filename"""
    # Replace invalid filename characters
    invalid_chars = '<>:"/\\|?*'
    for char in invalid_chars:
        filename = filename.replace(char, '_')
    # Remove leading/trailing spaces and dots
    filename = filename.strip('. ')
    return filename


def load_product_data():
    """Load products from Excel file"""
    if not os.path.exists(EXCEL_FILE):
        raise FileNotFoundError(f"Excel file not found: {EXCEL_FILE}")
    
    df = pd.read_excel(EXCEL_FILE, usecols=["sku", "model", "brand"])
    
    # Create list of tuples (sku, model, brand)
    products = []
    for index, row in df.iterrows():
        products.append((row["sku"], row["model"], row["brand"]))
    
    return products


def preprocess_html_content(html_content):
    """Preprocess HTML to handle unwrapped text and convert <pre><code> tags to <p> tags"""
    html_content = html_content.replace("<pre><code>", "<p>")
    html_content = html_content.replace("</code></pre>", "</p>")
    html_content = re.sub(r"<pre>(.*?)</pre>", r"<p>\1</p>", html_content, flags=re.DOTALL)
    html_content = re.sub(r"<code>(.*?)</code>", r"<p>\1</p>", html_content, flags=re.DOTALL)
    return html_content


def format_html(html_content):
    """Format HTML according to specifications"""
    try:
        html_content = preprocess_html_content(html_content)
        soup = BeautifulSoup(html_content, "html.parser")

        body = soup.body
        if not body:
            return html_content

        # Remove 'SEARCH WITH' section
        search_with_tag = None
        for tag in body.find_all(['h4', 'h3', 'p']):
            if tag.get_text(strip=True).upper() == 'SEARCH WITH':
                search_with_tag = tag
                break
        
        if search_with_tag:
            next_tag = search_with_tag
            while next_tag:
                to_remove = next_tag
                next_tag = next_tag.next_sibling
                if hasattr(to_remove, 'decompose'):
                    to_remove.decompose()

        # Find first content paragraph
        first_content_para = body.find("p", recursive=False)
        if not first_content_para:
            return html_content

        # Add "Why We Like It So Much" heading
        title_heading = soup.new_tag("h2")
        title_heading.string = "Why We Like It So Much"
        body.insert(0, title_heading)

        # Split main paragraph into 70-word chunks
        main_content = first_content_para.get_text()
        first_content_para.decompose()

        sentences = re.split(r"(?<=[.!?])\s+", main_content)
        current_para = []
        word_count = 0
        paragraphs = []

        for sentence in sentences:
            sentence_words = len(sentence.split())
            if word_count + sentence_words > 70 and word_count > 0:
                paragraphs.append(" ".join(current_para))
                current_para = [sentence]
                word_count = sentence_words
            else:
                current_para.append(sentence)
                word_count += sentence_words

        if current_para:
            paragraphs.append(" ".join(current_para))

        for para_text in paragraphs:
            new_para = soup.new_tag("p")
            new_para.string = para_text
            body.append(new_para)

        # Convert KEY POINTS to h2
        for p in body.find_all("p", recursive=False):
            if p.get_text().strip() == "KEY POINTS":
                h2_key_points = soup.new_tag("h2")
                h2_key_points.string = "KEY POINTS"
                p.replace_with(h2_key_points)
                break

        # Convert questions to h3
        for p in body.find_all("p", recursive=False):
            text = p.get_text().strip()
            if text.endswith("?"):
                h3_question = soup.new_tag("h3")
                h3_question.string = text
                p.replace_with(h3_question)

        # Convert all-caps sections to h4
        section_heading_pattern = re.compile(r"^[A-Z\s]+$")
        for p in body.find_all("p", recursive=False):
            text = p.get_text().strip()
            if section_heading_pattern.match(text) and len(text.split()) <= 3:
                h4_section = soup.new_tag("h4")
                h4_section.string = text
                p.replace_with(h4_section)

        # Process key point sections and add blue class to last sentence
        h3_elements = body.find_all("h3")
        for i, h3 in enumerate(h3_elements):
            current = h3.next_sibling
            section_elements = []

            while current and (i == len(h3_elements) - 1 or current != h3_elements[i + 1]):
                if current.name:
                    section_elements.append(current)
                next_element = current.next_sibling
                current = next_element

            paragraphs = [el for el in section_elements if el.name == "p" and el.get_text().strip()]
            if paragraphs:
                last_para = paragraphs[-1]
                text = last_para.get_text()
                sentences = re.split(r"(?<=[.!?])\s+", text)
                
                if sentences:
                    if len(sentences) > 1:
                        last_para.string = " ".join(sentences[:-1])
                        blue_para = soup.new_tag("p", attrs={"class": "blue"})
                        blue_para.string = sentences[-1]
                        last_para.insert_after(blue_para)
                    else:
                        last_para["class"] = "blue"

        return str(soup)

    except Exception as e:
        print(f"Error formatting HTML: {e}")
        return html_content


def clean_html(html_content):
    """Clean and format HTML content"""
    try:
        # 1. Wash HTML
        try:
            data = {"Html": html_content}
            response = requests.post(HTML_WASHER_API, headers=HTML_WASHER_HEADERS, data=data)
            if response.status_code == 200:
                html_content = response.json().get("result", html_content)
        except Exception as e:
            print(f"HTML Washer API error: {e}")

        # 2. Remove images
        soup = BeautifulSoup(html_content, "html.parser")
        for img in soup.find_all("img"):
            img.decompose()
        html_str = str(soup)

        # 3. Trim before ANSWER marker
        answer_marker_index = html_str.find("<p>ANSWER</p>")
        if answer_marker_index != -1:
            content_start = html_str.find("<p>", answer_marker_index + len("<p>ANSWER</p>"))
            if content_start != -1:
                html_str = html_str[content_start:]

        # 4. Create proper HTML structure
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
        return format_html(formatted_html)

    except Exception as e:
        print(f"Error cleaning HTML: {e}")
        return html_content


# Load test data from Excel
test_products = load_product_data()

# Parametrize tests with product data
@pytest.mark.parametrize("sku,model,brand", test_products)
def test_extract_product_description(driver, setup_output_dir, sku, model, brand):
    """Extract product description for each product"""
    
    print(f"\n{'='*60}")
    print(f"Processing: {brand} {model} (SKU: {sku})")
    print(f"{'='*60}")
    
    # Navigate to WebPilot
    driver.get("https://www.webpilot.ai/home?mode=search&lang=en-US")
    
    # Add cookie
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
        driver.refresh()
        time.sleep(2)
    except Exception as e:
        print(f"Warning: Could not add cookie: {e}")
    
    wait = WebDriverWait(driver, 15)
    
    # 1. FIND INPUT AND TYPE QUERY
    try:
        search_input = wait.until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "textarea.ant-input.css-lqrz2r"))
        )
        
        # Construct search query with SKU, brand, and model
        fixed_phrase = (
            "Answering in English, please provide a complete, "
            "exhaustive product description that includes features, "
            "specifications, and any other descriptive information "
            "you can find on the "
        )
        search_query = f"{fixed_phrase}{sku} {brand} {model}"
        
        print(f"Entering search query...")
        search_input.clear()
        
        # Type more naturally - simulate human typing
        for char in search_query:
            search_input.send_keys(char)
            time.sleep(0.05)  # Small delay between keystrokes
        
        # 2. SUBMIT THE SEARCH
        submit_button = driver.find_element(By.CLASS_NAME, "_submit-input_1pgs0_33")
        submit_button.click()
        print(f"Search submitted. Waiting {WAIT_TIME} seconds for results...")
        
        # Wait for results
        print(f"Waiting {WAIT_TIME} seconds for results to load...")
        time.sleep(WAIT_TIME)
        
        # 3. EXTRACT RESULTS FROM SPECIFIC CONTAINER
        print("Extracting content from target element...")
        try:
            # First, try the primary container: .ant-row-space-between > div:nth-child(1)
            target_element = driver.find_element(
                By.CSS_SELECTOR, 
                ".ant-row-space-between > div:nth-child(1)"
            )
            
            # Check the TEXT content (not HTML) to see if it starts with "SEARCH WITH"
            element_text = target_element.text.strip()
            
            if element_text.upper().startswith("SEARCH WITH"):
                print(f"Detected 'SEARCH WITH' in text content - using alternative selector...")
                print(f"First 100 chars of text: {element_text[:100]}")
                # Use alternative selector
                target_element = driver.find_element(
                    By.CSS_SELECTOR,
                    "div.ant-col-xs-24:nth-child(2)"
                )
                html_content = target_element.get_attribute("outerHTML")
                print(f"✓ Content extracted from alternative container (div.ant-col-xs-24:nth-child(2))")
            else:
                print(f"✓ Content looks good - using primary container")
                print(f"First 100 chars of text: {element_text[:100]}")
                html_content = target_element.get_attribute("outerHTML")
                
        except Exception as e:
            print(f"Warning: Could not find target element, falling back to body")
            print(f"Error: {e}")
            body_element = driver.find_element(By.TAG_NAME, "body")
            html_content = body_element.get_attribute("outerHTML")
        
        html_content = preprocess_html_content(html_content)
        
        # 4. CLEAN AND FORMAT
        cleaned_html = clean_html(html_content)
        
        # 5. SAVE TO FILE
        output_file = os.path.join(setup_output_dir, f"{sku}.HTML")
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(cleaned_html)
        
        file_size = os.path.getsize(output_file)
        print(f"✓ Saved to {output_file} ({file_size} bytes)")
        print(f"{'='*60}\n")
        
        # Assert that file was created and has content
        assert os.path.exists(output_file), f"Output file not created: {output_file}"
        assert file_size > 0, f"Output file is empty: {output_file}"
        
    except Exception as e:
        print(f"✗ Error processing {brand} {model}: {e}")
        pytest.fail(f"Failed to extract product description: {e}")


if __name__ == "__main__":
    # Run with: pytest -v -n 3 test_product_extractor.py
    # -v for verbose
    # -n 3 for 3 parallel workers (requires pytest-xdist)
    pytest.main([__file__, "-v", "-n", "3"])