#!/usr/bin/env python3
"""
cms_detector.py - Batch CMS detection with Resume Capability
Usage: python3 cms_detector.py list_of_urls.txt [--threads N] [--verbose]
"""

import requests
import json
import os
import csv
import sys
import argparse
import yaml 
import concurrent.futures 
import threading
import warnings
import subprocess
from typing import Dict, List, Optional, Set
from urllib.parse import urlparse
from collections import Counter

# Suppress annoying warnings from libraries
warnings.filterwarnings("ignore")

# Third-party CMS detection libraries
try:
    from tqdm import tqdm
    TQDM_AVAILABLE = True
except ImportError:
    TQDM_AVAILABLE = False

from Wappalyzer import Wappalyzer, WebPage
from webtech.webtech import WebTech
# builtwith is now handled via builtwith_wrapper.py to isolate noise

from cmseek_wrapper import CMSeeKWrapper

# --- CONFIGURATION ---
OUTPUT_DIR = "cms_output"
JSON_DIR = os.path.join(OUTPUT_DIR, "json_reports")
CSV_FILE = os.path.join(OUTPUT_DIR, "summary_results.csv")
SUCCESS_LOG = os.path.join(OUTPUT_DIR, "success.log")
ERROR_LOG = os.path.join(OUTPUT_DIR, "errors.log")
CONFIG_FILE = "cms_config.yaml"

# HARD TIMEOUT LIMIT (Seconds)
HARD_WATCHDOG_LIMIT = 30

# --- THREADING LOCKS ---
print_lock = threading.Lock()
log_lock = threading.Lock()
csv_lock = threading.Lock()

def safe_print(*args, **kwargs):
    """Thread-safe print function that plays nice with tqdm if available"""
    with print_lock:
        if TQDM_AVAILABLE:
            tqdm.write(" ".join(map(str, args)), **kwargs)
        else:
            print(*args, **kwargs)

class CMSDetector:
    """Detects CMS and technologies used by a website"""
    
    def __init__(self, config_path: str, timeout: int = 15, verbose: bool = False):
        self.timeout = timeout
        self.verbose = verbose
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (NGO News Scraper Bot) Contact: your-email@ngo.org'
        })
        
        self.load_config(config_path)

    def load_config(self, config_path: str):
        """Reads the YAML configuration file"""
        try:
            with open(config_path, 'r') as f:
                config = yaml.safe_load(f)
            
            self.TECH_ALIASES = config.get('tech_aliases', {})
            self.IGNORED_TECHS = set(config.get('ignored_techs', []))
            self.NON_CMS_TECHS = set(config.get('non_cms_techs', []))
            
            # Config load is once at start, okay to print
            if self.verbose:
                safe_print(f"✅ Loaded configuration from {config_path}")
            
        except FileNotFoundError:
            safe_print(f"❌ Error: Config file '{config_path}' not found.")
            sys.exit(1)
        except Exception as e:
            safe_print(f"❌ Error reading config file: {e}")
            sys.exit(1)
    
    def _run_with_hard_timeout(self, func, task_name):
        """
        Runs a function with a strict watchdog timer. 
        If it takes longer than HARD_WATCHDOG_LIMIT, it stops waiting.
        """
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(func)
            try:
                return future.result(timeout=HARD_WATCHDOG_LIMIT)
            except concurrent.futures.TimeoutError:
                if self.verbose:
                    safe_print(f"   ⏱️  TIMEOUT: {task_name} took longer than {HARD_WATCHDOG_LIMIT}s. Skipping.")
                return None
            except Exception as e:
                if self.verbose:
                    safe_print(f"   ❌ Error in {task_name}: {e}")
                return None
            

    def detect_all(self, url: str) -> Dict:
        domain = urlparse(url).netloc
        if self.verbose:
            safe_print(f"🚀 [{domain}] Starting scan...")
            
        # 1. Basic Connection Check
        def run_initial_connect():
            return self.session.get(url, timeout=self.timeout)
            
        response = self._run_with_hard_timeout(run_initial_connect, "Initial Connection")

        # If response is None, it meant it Timed Out or Crashed
        if not response:
            if self.verbose:
                safe_print(f"❌ [{domain}] Connection Failed or Timeout")
            return {
                'url': url,
                'status_code': 0,
                'error': "Timeout or Connection Failure",
                'predicted_cms': 'Connection Failed',
                'technology_counts': {}
            }

        status_code = response.status_code
        headers = dict(response.headers)
        
        results = {
            'url': url,
            'status_code': status_code
        }

        if status_code != 200:
            if self.verbose:
                safe_print(f"⚠️  [{domain}] Status Code {status_code} - Stopping scan.")
            results['predicted_cms'] = "Error/Redirect"
            results['technology_counts'] = {}
            return results
        
        # Method 1: Wappalyzer
        if self.verbose: safe_print(f"🔍 [{domain}] Method 1: Wappalyzer")
        def run_wappalyzer():
            wapp = Wappalyzer.latest()
            wp = WebPage.new_from_url(url)
            return sorted(list(wapp.analyze(wp)))

        wapp_result = self._run_with_hard_timeout(run_wappalyzer, "Wappalyzer")
        results['wappalyzer'] = wapp_result if wapp_result else []

        # Method 2: webtech
        if self.verbose: safe_print(f"🔍 [{domain}] Method 2: webtech")
        def run_webtech():
            wt = WebTech(options={'json': True})
            return wt.start_from_url(url, timeout=self.timeout)

        wt_result = self._run_with_hard_timeout(run_webtech, "WebTech")
        results['webtech'] = wt_result if wt_result else {}

        # Method 3: builtwith (via wrapper)
        if self.verbose: safe_print(f"🔍 [{domain}] Method 3: builtwith")
        
        def run_builtwith():
            # Run external script to ensure stdout isolation
            cmd = [sys.executable, 'builtwith_wrapper.py', url]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
                if proc.returncode == 0 and proc.stdout.strip():
                    return json.loads(proc.stdout)
                else:
                    return {}
            except Exception:
                return {}
            
        bw_result = self._run_with_hard_timeout(run_builtwith, "BuiltWith")
        results['builtwith'] = bw_result if bw_result else {}
        
        # Method 4: HTTP Header Analysis
        if self.verbose: safe_print(f"🔍 [{domain}] Method 4: HTTP Headers")
        def run_headers():
            return self._analyze_headers(headers)

        header_results = self._run_with_hard_timeout(run_headers, "HTTP Headers")
        results['headers'] = header_results if header_results else {}
        
        # Method 5: CMSeeK
        if self.verbose: safe_print(f"🔍 [{domain}] Method 5: CMSeeK")
        try:
            wrapper = CMSeeKWrapper()
            cmseek_raw = wrapper.scan(url, verbose=self.verbose)
            results["cmseek"] = cmseek_raw
        except Exception as e:
            results["cmseek"] = {"error": str(e)}
        
        # --- Summarize and Predict ---
        detected_cms_list = self._summarize_cms(results)
        tech_counts = Counter(detected_cms_list)
        sorted_counts = tech_counts.most_common()
        
        # Predict
        predicted_cms = None
        lowercase_non_cms = {t.lower() for t in self.NON_CMS_TECHS}

        for tech, count in sorted_counts:
            if tech.lower() not in lowercase_non_cms:
                predicted_cms = tech
                break
        
        if not predicted_cms:
            predicted_cms = "Unknown"
        
        if self.verbose:
            safe_print(f"✅ [{domain}] Finished. Predicted: {predicted_cms}")

        # Reorder for final output
        final_ordered_results = {
            'url': results['url'],
            'status_code': results['status_code'],
            'predicted_cms': predicted_cms,
            'technology_counts': dict(sorted_counts), 
            'summary_list': detected_cms_list
        }
        
        # Merge raw data
        for key, value in results.items():
            if key not in final_ordered_results:
                final_ordered_results[key] = value
        
        return final_ordered_results



    def _analyze_headers(self, headers: Dict) -> Dict:
        results = {}
        indicators = {
            'X-Powered-By': headers.get('X-Powered-By', 'Not found'),
            'Server': headers.get('Server', 'Not found'),
            'X-Generator': headers.get('X-Generator', 'Not found'),
        }
        results.update(indicators)
        if 'wordpress' in str(headers.get('X-Powered-By', '')).lower():
            results['wordpress_detected'] = True
        return results
   
    def _summarize_cms(self, results: Dict) -> List[str]:
        master_list: List[str] = []

        def clean_and_add(name, source_set):
            if not name: return
            n = str(name).strip()
            final_name = self.TECH_ALIASES.get(n, n)
            if final_name in self.IGNORED_TECHS: return
            source_set.add(final_name)

        # Wappalyzer
        wapp_votes = set()
        if isinstance(results.get('wappalyzer'), list):
            for tech in results['wappalyzer']: clean_and_add(tech, wapp_votes)
        master_list.extend(wapp_votes)

        # WebTech
        wt_votes = set()
        if isinstance(results.get('webtech'), dict) and 'tech' in results['webtech']:
            for tech in results['webtech']['tech']:
                name = tech.get('name') if isinstance(tech, dict) else tech
                clean_and_add(name, wt_votes)
        master_list.extend(wt_votes)

        # BuiltWith
        bw_votes = set()
        if isinstance(results.get('builtwith'), dict):
            for category, techs in results['builtwith'].items():
                for tech in techs: clean_and_add(tech, bw_votes)
        master_list.extend(bw_votes)

        # CMSeeK
        cmseek_votes = set()
        if isinstance(results.get('cmseek'), dict):
            clean_and_add(results['cmseek'].get('cms_name'), cmseek_votes)
        master_list.extend(cmseek_votes)

        junk = {"wp"}
        return [item for item in master_list if item.lower() not in junk]

def setup_environment():
    """Creates output directories if they don't exist"""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if not os.path.exists(JSON_DIR):
        os.makedirs(JSON_DIR)
    
    if not os.path.exists(CSV_FILE):
        with open(CSV_FILE, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['Domain', 'Status', 'Predicted CMS', 'Detected Technologies'])

def get_processed_domains() -> Set[str]:
    """Reads the CSV file and returns a set of domains that have already been processed"""
    processed = set()
    if not os.path.exists(CSV_FILE):
        return processed
    
    try:
        with open(CSV_FILE, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)
            next(reader, None) 
            for row in reader:
                if row and row[0]: 
                    processed.add(row[0])
    except Exception as e:
        safe_print(f"⚠️  Warning: Could not read existing CSV to resume ({e})")
    
    return processed

def append_to_log(filename, message):
    """Writes a line to a log file immediately"""
    with log_lock:
        with open(filename, 'a', encoding='utf-8') as f:
            f.write(f"{message}\n")

def append_to_csv(data):
    """Writes a row to the CSV immediately"""
    with csv_lock:
        with open(CSV_FILE, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(data)

def process_url(task_info):
    """Worker function to process a single URL"""
    url, index, total_count, detector = task_info
    
    check_url = url
    if not check_url.startswith("http://") and not check_url.startswith("https://"):
        check_url = "https://" + check_url
    
    domain = urlparse(check_url).netloc
    
    # Note: detector.detect_all handles its own verbosity
    result = detector.detect_all(check_url)
    
    status = result.get('status_code', 0)
    predicted = result.get('predicted_cms', 'Unknown')
    
    if status == 200:
        log_msg = f"{result['url']} - {status} - {predicted}"
        append_to_log(SUCCESS_LOG, log_msg)
        
        json_filename = f"cms_{domain.replace(':', '_')}.json"
        json_path = os.path.join(JSON_DIR, json_filename)
        
        try:
            with open(json_path, 'w') as f:
                json.dump(result, f, indent=2, default=str)
            if detector.verbose:
                safe_print(f"   💾 [{domain}] JSON saved to {json_filename}")
        except Exception as e:
            safe_print(f"   ❌ Error saving JSON for {domain}: {e}")
        
    else:
        log_msg = f"{result['url']} - {status} - {result.get('error', 'HTTP Error')}"
        append_to_log(ERROR_LOG, log_msg)
        if detector.verbose:
            safe_print(f"   ⚠️  [{domain}] Logged to error log.")

    tech_list = list(result.get('technology_counts', {}).keys())
    tech_string = ";".join(tech_list)
    
    append_to_csv([domain, status, predicted, tech_string])
    if detector.verbose:
        safe_print(f"   📝 [{domain}] Added to CSV")

def main():
    parser = argparse.ArgumentParser(description='Batch CMS Detector')
    parser.add_argument('input_file', help='Path to text file containing list of URLs')
    parser.add_argument('--threads', '-t', type=int, default=3, help='Number of threads to use (default: 3)')
    parser.add_argument('--verbose', '-v', action='store_true', help='Enable verbose output (shows individual detection methods)')
    args = parser.parse_args()

    setup_environment()
    detector = CMSDetector(config_path=CONFIG_FILE, verbose=args.verbose)

    try:
        with open(args.input_file, 'r') as f:
            raw_urls = [line.strip() for line in f if line.strip()]
    except FileNotFoundError:
        safe_print(f"❌ Error: File '{args.input_file}' not found.")
        sys.exit(1)

    processed_domains = get_processed_domains()
    if processed_domains:
        safe_print(f"🔄 Found {len(processed_domains)} domains in CSV. Resuming scan...")

    # Filter URLs to process
    urls_to_scan = []
    for raw_url in raw_urls:
        check_url = raw_url
        if not check_url.startswith("http://") and not check_url.startswith("https://"):
            check_url = "https://" + check_url
        domain = urlparse(check_url).netloc
        
        if domain in processed_domains:
            continue
        urls_to_scan.append(raw_url)

    skipped_count = len(raw_urls) - len(urls_to_scan)
    if skipped_count > 0:
        safe_print(f"⏩ Skipped {skipped_count} already processed domains.")

    if args.verbose:
        print(f"🚀 Starting batch scan of {len(urls_to_scan)} URLs with {args.threads} threads...")
        print(f"📂 Output directory: {OUTPUT_DIR}/")
        print("-" * 60)
    else:
        print(f"🚀 Scanning {len(urls_to_scan)} URLs ({args.threads} threads)...")

    # Create task arguments
    tasks = []
    for i, url in enumerate(urls_to_scan, 1):
        tasks.append((url, i, len(urls_to_scan), detector))

    with concurrent.futures.ThreadPoolExecutor(max_workers=args.threads) as executor:
        futures = [executor.submit(process_url, task) for task in tasks]
        
        iterator = concurrent.futures.as_completed(futures)
        
        if not args.verbose and TQDM_AVAILABLE:
            iterator = tqdm(iterator, total=len(urls_to_scan), unit="site")
            
        for future in iterator:
            try:
                future.result()
            except Exception as e:
                safe_print(f"❌ Thread Exception: {e}")

    print("\n✅ Batch processing complete!")

if __name__ == '__main__':
    main()
