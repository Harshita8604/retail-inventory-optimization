"""Every assumption in the project lives here. Change a value and re-run."""

# ---- ASSUMED: the dataset has no stock, cost or lead-time data ----
LEAD_TIME_WEEKS = 3         # supplier lead time, same for every product
REVIEW_WEEKS = 1            # stock is reviewed once a week
SERVICE_Z = 1.645           # z-score for a 95% target (normal errors assumed)
UNIT_COST_RATIO = 0.55      # unit cost = 55% of the product's median selling price
STOCK_COVER_WEEKS = (0, 20) # SIMULATED stock = uniform random weeks of recent demand
RANDOM_SEED = 42

# ---- Analysis choices ----
HORIZON = LEAD_TIME_WEEKS + REVIEW_WEEKS  # weeks an order must cover
VOID_DAYS = 7               # a full cancellation within this many days voids the sale
MIN_ACTIVE_WEEKS = 26       # products sold in fewer weeks are not forecast
RECENT_WEEKS = 26           # window for recent demand level and variability
OVERSTOCK_COVER_WEEKS = 12  # stock beyond this many weeks of forecast is excess
SELECT_FOLDS = 3            # backtest folds used to choose the forecast method
TEST_FOLDS = 3              # later folds, used only to report accuracy
