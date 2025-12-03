# CMS Detector & Tech Stack Analyzer

A robust, multithreaded utility designed to identify Content Management Systems (CMS) and underlying web technologies across large lists of URLs. It aggregates results from multiple detection engines to provide a "best guess" prediction for the primary CMS.

## Core Features

*   **Consensus Detection:** Combines results from Wappalyzer, WebTech, BuiltWith, CMSeeK, and HTTP headers to reduce false negatives.
*   **Multithreading:** customizable thread pool for faster batch processing.
*   **Resume Capability:** Automatically skips domains present in the summary CSV, allowing you to stop and restart scans without losing progress.
*   **Structured Output:**
    *   **CSV:** A high-level summary for quick analysis.
    *   **JSON:** Detailed reports for every domain, containing raw data from all detection methods.
*   **Smart Configuration:** Uses `cms_config.yaml` to alias technology names (e.g., normalizing "wp" to "WordPress") and filter out common libraries (like jQuery or Bootstrap) when predicting the main CMS.

## Installation

1.  **Clone the repository:**
    ```bash
    git clone <repository-url>
    cd git-ready
    ```

2.  **Install Python dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

    *Note: The CMSeeK engine is handled via a wrapper and will automatically download/configure itself in a local subdirectory on the first run.*

## Usage

### Basic Scan
Create a text file (e.g., `targets.txt`) with one URL per line.
```bash
python3 cms_detector.py targets.txt
```

### Multithreading & Verbosity
Speed up the scan by increasing threads (default is 3), or enable verbose mode to debug individual requests.

```bash
# Run with 10 concurrent threads
python3 cms_detector.py targets.txt --threads 10

# Run sequentially with detailed logging (disables progress bar)
python3 cms_detector.py targets.txt --threads 1 --verbose
```

## Output Structure

Results are saved in the `cms_output/` directory.

### Summary CSV (`cms_output/summary_results.csv`)
This file allows for quick sorting and filtering.

| Domain | Status | Predicted CMS | Detected Technologies |
| :--- | :--- | :--- | :--- |
| `example.com` | 200 | **WordPress** | WordPress; MySQL; PHP; Yoast SEO; jQuery |
| `asdf.com` | 200 | **Drupal** | Drupal; Apache; PHP 8.1; Google Analytics |
| `qwerty.com` | 403 | **Unknown** | Cloudflare; HSTS |

### JSON Reports (`cms_output/json_reports/`)
Each domain gets a dedicated JSON file (e.g., `cms_example.com.json`) containing the full raw data:

```json
{
  "url": "https://example.com",
  "status_code": 200,
  "predicted_cms": "WordPress",
  "wappalyzer": ["WordPress", "PHP", "jQuery"],
  "headers": { "X-Powered-By": "PHP/7.4" },
  "cmseek": { "cms_id": "wp", "cms_name": "WordPress" }
}
```

## Configuration

The `cms_config.yaml` file controls how predictions are made:

*   **`tech_aliases`**: Normalizes different names for the same tech (e.g., maps "wp" -> "WordPress").
*   **`non_cms_techs`**: A list of technologies (like "jQuery", "Nginx", "Apache") that should be recorded but *ignored* when the script tries to guess the primary CMS.
