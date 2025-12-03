#!/usr/bin/env python3
"""
CMSeeK Wrapper - Use CMSeeK as a command-line tool or Python library

Usage as CLI:
    python3 cmseek_wrapper.py https://example.com
    python3 cmseek_wrapper.py https://site1.com https://site2.com

Usage as library:
    from cmseek_wrapper import CMSeeKWrapper
    
    wrapper = CMSeeKWrapper()
    result = wrapper.scan('https://example.com')
    print(result)  # Returns dict with CMS info
"""

import os
import sys
import subprocess
import zipfile
import urllib.request
import json
import time
from pathlib import Path
from urllib.parse import urlparse
from typing import Dict, Optional


class CMSeeKWrapper:
    """Wrapper for CMSeeK CMS detection tool"""
    
    def __init__(self, cmseek_dir: Optional[Path] = None):
        """
        Initialize CMSeeK wrapper
        
        Args:
            cmseek_dir: Path to CMSeeK directory (default: ./CMSeeK-master)
        """
        self.cmseek_dir = cmseek_dir or Path("./CMSeeK-master")
        self.cmseek_zip_url = "https://github.com/Tuhinshubhra/CMSeeK/archive/refs/heads/master.zip"
        self.cmseek_zip = Path("./cmseek.zip")
        
        # Ensure CMSeeK is installed
        self._ensure_installed()
    
    def _normalize_url(self, url: str) -> str:
        """Add https:// if no scheme is present"""
        if not url.startswith(('http://', 'https://')):
            return f'https://{url}'
        return url
    
    def _ensure_installed(self):
        """Download and install CMSeeK if not present"""
        if self.cmseek_dir.exists():
            return
        
        print(f"📥 Downloading CMSeeK...")
        urllib.request.urlretrieve(self.cmseek_zip_url, self.cmseek_zip)
        
        print(f"📦 Extracting...")
        with zipfile.ZipFile(self.cmseek_zip, 'r') as zip_ref:
            zip_ref.extractall(".")
        
        self.cmseek_zip.unlink()
        
        print(f"📦 Installing requirements...")
        req_file = self.cmseek_dir / "requirements.txt"
        subprocess.run(
            ["pip3", "install", "-r", str(req_file)],
            capture_output=True
        )
        print(f"✅ CMSeeK ready")
    
    def scan(self, url: str, timeout: int = 60, verbose: bool = False) -> Dict:
        """
        Scan a URL with CMSeeK
        
        Args:
            url: URL to scan (https:// will be added if missing)
            timeout: Timeout in seconds (default: 60)
            verbose: Print status messages (default: False)
            
        Returns:
            Dict with CMS detection results
        """
        # Normalize URL
        url = self._normalize_url(url)
        
        # Calculate result path early to check cache
        domain = urlparse(url).netloc
        result_file = self.cmseek_dir / "Result" / domain / "cms.json"

        # Check if valid result exists (less than 24 hours old)
        if result_file.exists():
            # Get file age in seconds
            file_age = time.time() - result_file.stat().st_mtime
            # 86400 seconds = 24 hours
            if file_age < 86400:
                if verbose:
                    hours_old = int(file_age / 3600)
                    print(f"⚡ Using cached result for {url} ({hours_old} hours old)")
                
                with open(result_file, 'r') as f:
                    return json.load(f)
        
        if verbose:
            print(f"🔍 Scanning: {url}")
        
        # Run CMSeeK in separate shell with timeout
        shell_cmd = f"cd {self.cmseek_dir} && timeout {timeout} python3 cmseek.py -u {url} --batch --no-redirect > /dev/null 2>&1"
        
        result = subprocess.run(shell_cmd, shell=True, timeout=timeout + 5)
        
        # Parse result
        if result_file.exists():
            with open(result_file, 'r') as f:
                data = json.load(f)
                if verbose:
                    print(f"✅ Scan completed")
                return data
        else:
            if verbose:
                print(f"❌ No result found")
            return {
                'url': url,
                'error': 'No CMS detected or scan failed',
                'cms_id': '',
                'cms_name': ''
            }
    
    def scan_multiple(self, urls: list, timeout: int = 60, verbose: bool = False) -> Dict[str, Dict]:
        """
        Scan multiple URLs
        
        Args:
            urls: List of URLs to scan
            timeout: Timeout per URL in seconds
            verbose: Print status messages
            
        Returns:
            Dict mapping URLs to their results
        """
        results = {}
        for url in urls:
            if verbose:
                print(f"\n{'='*80}")
            results[url] = self.scan(url, timeout, verbose)
            if verbose:
                print(f"{'='*80}\n")
        return results


def main():
    """Command-line interface"""
    if len(sys.argv) < 2:
        print("Usage: python3 cmseek_wrapper.py <url> [url2] [url3] ...")
        print("\nExample:")
        print("  python3 cmseek_wrapper.py https://example.com")
        print("  python3 cmseek_wrapper.py https://site1.com https://site2.com")
        sys.exit(1)
    
    urls = sys.argv[1:]
    
    print("🚀 CMSeeK Wrapper\n")
    
    wrapper = CMSeeKWrapper()
    
    if len(urls) == 1:
        # Single URL
        result = wrapper.scan(urls[0], verbose=True)
        print(f"\n📊 Result:")
        print(json.dumps(result, indent=2))
    else:
        # Multiple URLs
        results = wrapper.scan_multiple(urls, verbose=True)
        print(f"\n📊 All Results:")
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()