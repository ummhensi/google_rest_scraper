# Restaurant & Business Data Scraper

A comprehensive Python scraper that collects business data for restaurants, cafes, and schools across major US cities using Google Places API and website enrichment.

## 🎯 Features

- **Multi-source data collection**: Google Places API + website crawling
- **Async processing**: Efficient concurrent operations
- **Rate limiting**: Respects API quotas and website politeness
- **Data enrichment**: Elevation, social media, and contact information
- **Multiple export formats**: CSV and XLSX
- **Ubuntu VPS ready**: Designed for server deployment

## 📊 Collected Data Fields

- Business Name
- Longitude & Latitude
- Contact email
- City & Country
- Social media links (Instagram, Facebook, X, TikTok, YouTube, LinkedIn, Pinterest)
- Rating (Google)
- Reviews (Number)
- Website
- Logo URL
- Elevation (m)

## 🏙️ Target Cities

The scraper focuses on the top 10 US cities:
1. New York, NY
2. Los Angeles, CA
3. Chicago, IL
4. Houston, TX
5. Phoenix, AZ
6. Philadelphia, PA
7. San Antonio, TX
8. San Diego, CA
9. Dallas, TX
10. San Jose, CA

## 🚀 Quick Start

### Prerequisites

- Python 3.10+
- Google Maps Platform API key with Places API and Elevation API enabled
- Ubuntu 20.04/22.04/24.04 (recommended)

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/restaurant_scraper.git
   cd restaurant_scraper
   ```

2. **Install system dependencies**
   ```bash
   sudo apt update
   sudo apt install -y python3 python3-venv python3-pip
   ```

3. **Create and activate virtual environment**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Configure API key**
   
   Option A: Environment variable
   ```bash
   export GOOGLE_MAPS_API_KEY="YOUR_API_KEY_HERE"
   ```
   
   Option B: Create .env file
   ```bash
   cp .env.sample .env
   nano .env
   # Add: GOOGLE_MAPS_API_KEY=YOUR_API_KEY_HERE
   ```

5. **Run the scraper**
   ```bash
   python -m src.main
   ```

## 📁 Project Structure

```
restaurant_scraper/
├── src/
│   ├── __init__.py
│   ├── main.py              # Entry point
│   ├── config.py            # Configuration settings
│   ├── places_client.py     # Google Places API client
│   ├── site_crawler.py      # Website enrichment
│   ├── orchestrator.py      # Main coordination logic
│   └── exporter.py          # Data export functionality
├── data/                    # Output directory
├── scripts/                 # Utility scripts
├── requirements.txt         # Python dependencies
├── .env.sample             # Environment variables template
├── .gitignore              # Git ignore rules
└── README.md               # This file
```

## ⚙️ Configuration

Edit `src/config.py` to customize:

- **Cities list**: Add or modify target cities
- **Search queries**: Adjust keywords for different business types
- **Search radius**: Modify search area (default: 5000m)
- **Rate limits**: Adjust API request frequency
- **Concurrency**: Control website crawling speed
- **Data limits**: Set maximum rows per run

## 📈 Usage Examples

### Basic scraping
```bash
python -m src.main
```

### Custom configuration
```python
# Edit src/config.py
CITIES = ["New York, NY", "Los Angeles, CA"]
CATEGORY_QUERIES = {
    "restaurants": ["restaurant", "cafe", "coffee shop"],
    "schools": ["high school", "secondary school"]
}
```

## 📊 Output Files

The scraper generates:
- `data/output.csv` - CSV format with all collected data
- `data/output.xlsx` - Excel format with all collected data

## 🔧 Advanced Features

### Data Merging
Use the included merge script to combine multiple scraping runs:

```bash
python scripts/merge_scraped_into_output.py \
  --src data/scrapped.xlsx --src-sheet Scraped \
  --dst data/output_mandatory2.xlsx --dst-sheet MandatoryAll \
  --max-total 10000 --key-cols "Business Name,Website"
```

### Scaling Tips

- **Increase data volume**: Add more cities, broaden keywords, or add place types
- **API optimization**: Adjust `PLACES_REQUESTS_PER_SECOND` in config
- **Website crawling**: Raise `WEBSITE_MAX_CONCURRENCY` cautiously
- **Rate limiting**: Monitor API usage and adjust accordingly

## 🛡️ Legal & Ethical Considerations

- **Respectful scraping**: Built-in rate limiting and politeness delays
- **API compliance**: Uses official Google Places API (not scraping)
- **Terms of service**: Respects website ToS with proper delays
- **Data usage**: Ensure compliance with local data protection laws

## 🐛 Troubleshooting

### Common Issues

1. **API Key Errors**
   - Ensure Google Maps Platform API key is valid
   - Enable Places API and Elevation API in Google Cloud Console
   - Check billing is enabled on your Google Cloud project

2. **Rate Limiting**
   - Reduce `PLACES_REQUESTS_PER_SECOND` in config
   - Increase delays between requests
   - Monitor API quota usage

3. **Website Crawling Issues**
   - Some sites block automated requests
   - Increase delays in `site_crawler.py`
   - Check for CAPTCHA or anti-bot measures

4. **Memory Issues**
   - Reduce `WEBSITE_MAX_CONCURRENCY`
   - Process smaller batches
   - Monitor system resources

### Debug Mode

Enable detailed logging by modifying the logging level in the source code.

## 📝 API Costs

- **Google Places API**: Pay-per-request model
- **Text Search**: ~$32 per 1,000 requests
- **Place Details**: ~$17 per 1,000 requests
- **Elevation API**: ~$5 per 1,000 requests

Monitor your usage in the Google Cloud Console.

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## ⚠️ Disclaimer

This tool is for educational and research purposes. Users are responsible for:
- Complying with all applicable laws and regulations
- Respecting website terms of service
- Obtaining proper permissions for data collection
- Using collected data ethically and responsibly

## 🆘 Support

For issues and questions:
1. Check the troubleshooting section above
2. Review the configuration options
3. Open an issue on GitHub
4. Check Google Places API documentation

## 🔄 Updates

- **v1.0.0**: Initial release with core functionality
- **v1.1.0**: Added elevation data and improved error handling
- **v1.2.0**: Enhanced social media detection and data merging
