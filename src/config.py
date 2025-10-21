CITIES = [
	"New York, NY",
	"Los Angeles, CA",
	"Chicago, IL",
	"Phoenix, AZ",
	"Philadelphia, PA",
	"San Antonio, TX",
	"San Diego, CA",
	"Dallas, TX",
	"San Jose, CA",
]

# Fast food / coffee shops / secondary schools
CATEGORY_QUERIES = [
	"fast food",
	"fast food restaurant",
	"coffee shop",
	"cafe",
	"espresso bar",
	"restaurant",
	"secondary school",
	"secondary schools",
	"high school",
	"public high school",
	"private high school",
	"charter high school",
]

SEARCH_RADIUS_METERS = 30000
PER_QUERY_PAGE_LIMIT = 3
PLACES_REQUESTS_PER_SECOND = 5.0

WEBSITE_MAX_CONCURRENCY = 6
WEBSITE_CANDIDATE_PATHS = [
	"/",
	"/contact",
	"/contact-us",
	"/contactus",
	"/about",
	"/about-us",
	"/staff",
	"/team",
	"/faculty",
	"/directory",
	"/administration",
	"/privacy",
	"/terms",
]
CRAWL_SOCIAL_PAGES = False

# Email extraction behavior
ALLOW_FREE_PROVIDER_EMAILS_ON_CONTACT = True
FREE_EMAIL_PROVIDERS = {"gmail.com","outlook.com","hotmail.com","yahoo.com","proton.me","protonmail.com","aol.com","icloud.com","me.com"}
EMAIL_ACCEPT_MIN_SCORE = 3
MAX_INTERNAL_PAGES = 10

# No guessing
GUESS_GENERIC_EMAIL_IF_MISSING = False
GENERIC_EMAIL_PRIORITY = ["info","contact","office","admin","hello","support","admissions"]

TARGET_MAX_ROWS = 6000
EXPORT_DIR = "data"

# Exclude big/global chains (name substrings and domains, lowercase)
EXCLUDED_BRAND_KEYWORDS = {
	"mcdonald", "burger king", "wendy", "starbucks", "dunkin", "taco bell",
	"kfc", "subway", "chipotle", "panera", "pizza hut", "domino", "popeyes",
	"jack in the box", "sonic drive-in", "arby's", "arby", "five guys",
	"panda express", "chick-fil-a", "chick fil a", "little caesars",
	"cold stone", "krispy kreme", "tim hortons", "pret a manger",
}
EXCLUDED_BRAND_DOMAINS = {
	"mcdonalds.com","burgerking.com","wendys.com","starbucks.com","dunkindonuts.com","dunkin.com",
	"tacobell.com","kfc.com","subway.com","chipotle.com","panerabread.com","pizzahut.com",
	"dominos.com","popeyes.com","jackinthebox.com","sonicdrivein.com","arbys.com","fiveguys.com",
	"pandaexpress.com","chick-fil-a.com","littlecaesars.com","coldstonecreamery.com","krispykreme.com",
	"timhortons.com","preta manger.com","pret.com",
}

# Email extraction tuning (already present, re-affirming defaults)
ALLOW_FREE_PROVIDER_EMAILS_ON_CONTACT = True
FREE_EMAIL_PROVIDERS = {"gmail.com","outlook.com","hotmail.com","yahoo.com","proton.me","protonmail.com","aol.com","icloud.com","me.com"}
EMAIL_ACCEPT_MIN_SCORE = 3
MAX_INTERNAL_PAGES = 10

# Keep: TARGET_MAX_ROWS, CATEGORY_QUERIES already include fast food/coffee/secondary schools

# Grid mode for higher coverage (Nearby Search per grid cell)
GRID_MODE = True
GRID_COVER_RADIUS_METERS = 25000   # how far from city center to cover
GRID_CELL_RADIUS_METERS = 1500     # Nearby search radius per cell
GRID_SPACING_METERS = 1500         # distance between grid centers
GRID_PER_CELL_PAGE_LIMIT = 3
GRID_PLACE_TYPES = ["restaurant","bar","cafe","bakery","school"]  # food/drink types to include

# Network timeouts for website enrichment
FETCH_TIMEOUT_S = 6
SITE_ENRICH_TIMEOUT_S = 12

# Fast enrich settings
FETCH_TIMEOUT_S = 6
SITE_ENRICH_TIMEOUT_S = 12
SITE_MAX_BYTES = 1500000          # cap bytes read per page (~1.5MB)
PER_SITE_MAX_PAGES = 4            # hard cap pages per site
BATCH_ENRICH_MAX_SECONDS = 45
SCHOOL_MIN_PERCENT = 0.10

# Keyword-fan mode (Text Search only, no grid)
FAN_MODE = True

FOOD_QUERY_LIST = [
	"restaurant","restaurants","bar","bars","cocktail bar","wine bar","gastropub","pub",
	"cafe","coffee shop","espresso bar","tea house","bakery","patisserie","dessert shop","ice cream shop",
	"pizza","pizzeria","burger","grill","steakhouse","bbq","sushi","ramen","taqueria","tacos",
	"sandwich shop","deli","brunch","breakfast restaurant","diner","bistro","seafood restaurant",
	"mediterranean restaurant","indian restaurant","middle eastern restaurant","thai restaurant",
	"chinese restaurant","korean restaurant","vietnamese restaurant","greek restaurant","lebanese restaurant",
	"ethiopian restaurant","vegan restaurant","vegetarian restaurant","organic cafe","food truck",
]

SCHOOL_QUERY_LIST = [
	"secondary school","secondary schools","high school","public high school","private high school","charter high school","academy high school",
]
