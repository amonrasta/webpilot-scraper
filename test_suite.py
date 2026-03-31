import pytest
from selenium import webdriver

# This fixture runs for EVERY test function
@pytest.fixture
def driver():
    driver = webdriver.Chrome()
    yield driver
    driver.quit()

def test_google_1(driver):
    driver.get("https://www.google.com")
    assert "Google" in driver.title

def test_google_2(driver):
    driver.get("https://www.google.com")
    assert "Google" in driver.title

def test_google_3(driver):
    driver.get("https://www.google.com")
    assert "Google" in driver.title