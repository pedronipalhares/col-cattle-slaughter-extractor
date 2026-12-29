import pandas as pd
import requests
import re
from io import BytesIO
import logging
from bs4 import BeautifulSoup
from pathlib import Path
import os
import sys

# Add the parent directory to the Python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from import_utils import ensure_datasets_dir, save_dataset

# Offline compatibility (tolerant import).
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from offline_io import track_run, record_series  # noqa: E402
OFFLINE_ENABLED = True

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

class ColombiaCattleSlaughterExtractor:
    def __init__(self):
        self.filename = 'COL_CATTLE_SLAUGHTER.csv'
        self.base_url = 'https://www.dane.gov.co/index.php/estadisticas-por-tema/agropecuario/encuesta-de-sacrificio-de-ganado'
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Connection': 'keep-alive',
        }
        
    def _fetch_data(self):
        """Fetch data from the DANE website"""
        try:
            logger.info("Fetching Colombian cattle slaughter data...")
            
            # Get the main page
            response = requests.get(
                self.base_url, 
                headers=self.headers,
                timeout=45
            )
            
            logger.info(f"Response status code: {response.status_code}")
            
            if response.status_code != 200:
                logger.error(f"Error fetching data: {response.status_code}")
                return None
            
            # Parse the HTML to find the Excel file link
            soup = BeautifulSoup(response.content, 'html.parser')
            link_list = soup.find_all('div', class_='btn-group btn-group-justified')
            
            if not link_list or len(link_list) < 3:
                logger.error("Could not find the Excel file link")
                return None
            
            # Get the Excel file URL
            excel_link = link_list[2].find('a', class_='btn btn-gray')
            if not excel_link or 'href' not in excel_link.attrs:
                logger.error("Could not find the Excel file link")
                return None
            
            excel_url = 'https://www.dane.gov.co/' + excel_link['href']
            logger.info(f"Excel file URL: {excel_url}")
            
            # Download the Excel file
            excel_response = requests.get(
                excel_url, 
                headers=self.headers,
                timeout=45
            )
            
            if excel_response.status_code != 200:
                logger.error(f"Error downloading Excel file: {excel_response.status_code}")
                return None
            
            # Process the Excel file
            df = pd.read_excel(
                BytesIO(excel_response.content),
                sheet_name='Cuadro 1',
                skiprows=9
            )
            
            return df
            
        except Exception as e:
            logger.error(f"Error fetching data: {str(e)}")
            return None
    
    def _process_data(self, df):
        """Process the raw data into a standardized format"""
        try:
            if df is None or df.empty:
                logger.error("No data to process")
                return None
                
            logger.info("Processing Colombian cattle slaughter data...")
            logger.info(f"Initial DataFrame shape: {df.shape}")
            logger.info(f"Initial columns: {df.columns.tolist()}")
            logger.info(f"First few rows:\n{df.head()}")
            
            # DANE sometimes appends footnote numbers to the labels.
            labels = {re.sub(r"[\s0-9¹²*]+$", "", str(c)).casefold(): c for c in df}
            fields = ["cabezas", "machos", "hembras", "terneros"]
            df = df.loc[:, [df.columns[0], *(labels[c] for c in fields)]].copy()
            df.columns = ["Date", "Heads", "Male", "Female", "Calves"]
            for name in df.columns[1:]:
                df[name] = pd.to_numeric(df[name], errors="coerce")
            df = df.loc[df["Heads"] > 0].copy()
            months = "ene feb mar abr may jun jul ago sep oct nov dic".split()

            def month_start(value):
                if isinstance(value, str):
                    match = re.search(r"([a-z]{3}).*?(20[0-9]{2})", value.strip().lower())
                    if match and match[1] in months:
                        return pd.Timestamp(int(match[2]), months.index(match[1]) + 1, 1)
                ts = pd.Timestamp(value)
                return ts.to_period("M").to_timestamp()

            df["Date"] = df["Date"].map(month_start)
            if df["Date"].isna().any() or df["Date"].duplicated().any():
                raise ValueError("Missing or duplicated month in DANE cattle table")

            # Sort by date
            df = df.sort_values('Date')
            
            logger.info(f"Final DataFrame shape: {df.shape}")
            logger.info(f"Final columns: {df.columns.tolist()}")
            logger.info(f"Final few rows:\n{df.head()}")
            
            return df
            
        except Exception as e:
            logger.error(f"Error processing data: {str(e)}")
            return None
    
    def _save_data(self, df):
        """Save the processed data to CSV file"""
        try:
            if df is None or df.empty:
                logger.error("No data to save")
                return
                
            # Get the datasets directory
            datasets_dir = ensure_datasets_dir()
            
            # Save data
            file_path = datasets_dir / self.filename
            save_dataset(df, file_path, index=False)
            logger.info(f"Saved Colombian cattle slaughter data to {file_path}")
            
        except Exception as e:
            logger.error(f"Error saving data: {str(e)}")
    
    def extract(self):
        """Main method to extract and process data"""
        try:
            logger.info("Starting Colombian cattle slaughter data extraction")
            
            # Fetch data
            raw_data = self._fetch_data()
            
            # Process data
            df = self._process_data(raw_data)
            
            # Save data if we have valid data
            if df is not None and not df.empty:
                self._save_data(df)
                logger.info(f"Successfully extracted data up to {df.Date.max()}")
                return df
            else:
                logger.error("No valid data to save")
                return None
            
        except Exception as e:
            logger.error(f"Failed to extract Colombian cattle slaughter data: {str(e)}")
            return None

def main():
    """Main function to run the extractor"""
    with track_run("col_cattle_slaughter") as stats:
        extractor = ColombiaCattleSlaughterExtractor()
        df = extractor.extract()
        if df is None or df.empty:
            return df
        metrics = [c for c in ["Heads", "Male", "Female", "Calves"] if c in df.columns]
        if metrics:
            long_records = []
            for metric in metrics:
                chunk = df[["Date", metric]].copy()
                chunk["value"] = pd.to_numeric(chunk[metric], errors="coerce")
                chunk["dims"] = [{"metric": metric}] * len(chunk)
                chunk["date"] = pd.to_datetime(chunk["Date"]).dt.date
                long_records.append(chunk[["date", "value", "dims"]])
            long = pd.concat(long_records, ignore_index=True).dropna(subset=["value"])
            if not long.empty:
                result = record_series(long, series_id="COL_CATTLE_SLAUGHTER", run_id=stats["run_id"])
                stats["rows_written"] += result.rows_written
                stats["rows_added"] += result.rows_added
                stats["rows_revised"] += result.rows_revised
        return df


def run():
    return main()


if __name__ == "__main__":
    main()
