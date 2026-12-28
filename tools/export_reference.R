# Export the reference results of the R package used by the Python test suite.
#
# Usage: Rscript tools/export_reference.R <path to the R package> <output folder> <dataset folder>
#
# <output folder> receives the reference cases (tests/reference), <dataset folder>
# the bundled datasets as CSV, to be converted by tools/build_datasets.py.

args <- commandArgs(TRUE)
pkg <- normalizePath(args[1])
out <- args[2]
data_out <- args[3]
dir.create(out, showWarnings = FALSE, recursive = TRUE)
dir.create(data_out, showWarnings = FALSE, recursive = TRUE)
out <- normalizePath(out)
data_out <- normalizePath(data_out)
suppressMessages(devtools::load_all(pkg, quiet = TRUE))

# numbers with 17 significant digits, datetimes as UTC, missing values as empty strings
write_df <- function(df, path) {
	df <- as.data.frame(df)
	for (n in names(df)) {
		x <- df[[n]]
		if (inherits(x, "POSIXct")) {
			stopifnot(all(is.na(x) | as.numeric(x) %% 1 == 0))
			df[[n]] <- format(x, "%Y-%m-%dT%H:%M:%S", tz = "UTC")
		} else if (is.numeric(x)) {
			df[[n]] <- ifelse(is.na(x), NA, sprintf("%.17g", x))
		}
	}
	write.csv(df, path, row.names = FALSE, na = "", quote = FALSE)
}

# datasets --------------------------------------------------------------------
write_df(investor, file.path(data_out, "investor.csv"))
write_df(marketprices, file.path(data_out, "marketprices.csv"))
write_df(portfolio_results, file.path(data_out, "portfolio_results.csv"))
write_df(portfolio_results_ts, file.path(data_out, "portfolio_results_ts.csv"))
write_df(DEanalysis$transactions, file.path(data_out, "deanalysis_transactions.csv"))
write_df(DEanalysis$marketprices, file.path(data_out, "deanalysis_marketprices.csv"))

# portfolio_compute -----------------------------------------------------------
cases <- list()
add_case <- function(name, trx, mkt, data = NULL, tz = "UTC", ...) {
	cases[[length(cases) + 1]] <<- list(name = name, trx = trx, mkt = mkt, data = data, tz = tz, args = list(...))
}

for (m in c("none", "count", "total", "value", "duration", "all")) {
	add_case(paste0("investor_", m), investor, marketprices, "investor", method = m)
}
add_case("investor_noshort", investor, marketprices, "investor", method = "all", allow_short = FALSE)
add_case("investor_inexact", investor, marketprices, "investor", method = "all", exact_market_prices = FALSE)
for (th in c("5 mins", "60 mins", "20 hours", "3 days", "30 days", "1 weeks")) {
	add_case(paste0("investor_threshold_", sub(" ", "", th)), investor, marketprices, "investor", method = "all", time_threshold = th)
}
add_case("investor_driven", investor, marketprices, "investor", method = "all", portfolio_driven_DE = TRUE)
for (m in c("count", "value", "all")) {
	add_case(paste0("investor_ts_", m), investor, marketprices, "investor", method = m, time_series_DE = TRUE)
	add_case(paste0("investor_tsassets_", m), investor, marketprices, "investor", method = m,
					 time_series_DE = TRUE, assets_time_series_DE = c("LSUG", "ACO"))
}

# all the investors of DEanalysis
trx_list <- split(DEanalysis$transactions, DEanalysis$transactions$investor)
for (i in names(trx_list)) {
	x <- trx_list[[i]]
	d <- paste0("deanalysis:", i)
	add_case(paste0("de_", i, "_inexact"), x, DEanalysis$marketprices, d, method = "all", exact_market_prices = FALSE)
	add_case(paste0("de_", i, "_ts"), x, DEanalysis$marketprices, d, method = "all", time_series_DE = TRUE)
	add_case(paste0("de_", i, "_driven"), x, DEanalysis$marketprices, d, method = "all", portfolio_driven_DE = TRUE)
	add_case(paste0("de_", i, "_noshort60"), x, DEanalysis$marketprices, d, method = "all",
					 allow_short = FALSE, time_threshold = "60 mins")
}

# random portfolios: few assets (with similar names), small integer quantities and
# prices, so that reversals, closings, equal prices and missing prices are frequent
random_case <- function(seed) {
	set.seed(seed)
	n <- sample(8:40, 1)
	tz <- sample(c("UTC", "America/New_York", "Europe/Rome"), 1)
	assets <- c("B", "AB", "A.B", "A_B", "a", "Z1")[seq_len(sample(2:6, 1))]
	start <- as.POSIXct("2021-03-08 06:30:00", tz = tz) # daylight saving time starts within the period
	dtt <- start + cumsum(sample(c(0, 60, 600, 3600, 5 * 3600, 86400, 3 * 86400), n, replace = TRUE))
	trx <- data.frame(
		investor = "rnd", type = sample(c("B", "S"), n, replace = TRUE), asset = sample(assets, n, replace = TRUE),
		quantity = sample(c(1:5, 0.5), n, replace = TRUE), price = sample(c(1:6, 2.35), n, replace = TRUE), datetime = dtt
	)
	mkt <- expand.grid(asset = assets, datetime = unique(as.numeric(dtt)), stringsAsFactors = FALSE)
	mkt$datetime <- as.POSIXct(mkt$datetime, origin = "1970-01-01", tz = tz)
	mkt$price <- sample(c(1:6, 2.35), nrow(mkt), replace = TRUE)
	mkt <- mkt[sample(nrow(mkt), ceiling(nrow(mkt) * sample(c(1, 0.8), 1))), ] # unsorted, some are missing
	mode <- sample(c("plain", "driven", "ts", "tsassets"), 1)
	a <- list(
		name = sprintf("random_%02d", seed), trx = trx, mkt = mkt, tz = tz,
		method = if (mode %in% c("ts", "tsassets")) sample(c("count", "value", "all"), 1) else "all",
		allow_short = sample(c(TRUE, FALSE), 1, prob = c(.8, .2)),
		time_threshold = sample(c("0 mins", "10 mins", "2 hours", "1 days"), 1, prob = c(.5, .2, .2, .1)),
		exact_market_prices = sample(c(TRUE, FALSE), 1)
	)
	if (mode == "driven") a$portfolio_driven_DE <- TRUE
	if (mode %in% c("ts", "tsassets")) a$time_series_DE <- TRUE
	if (mode == "tsassets") a$assets_time_series_DE <- I(unique(sample(trx$asset, 3)))
	do.call(add_case, a)
}
for (s in 1:60) random_case(s)

run_case <- function(case) {
	n_missing <- 0
	res <- withCallingHandlers(
		suppressMessages(do.call(portfolio_compute, c(list(case$trx, case$mkt), case$args))),
		warning = function(w) {
			if (grepl("No market prices", conditionMessage(w))) n_missing <<- n_missing + 1
			invokeRestart("muffleWarning")
		}
	)
	ts <- isTRUE(case$args$time_series_DE)
	ptf <- if (ts) res$portfolio else res
	write_df(ptf, file.path(out, paste0(case$name, ".portfolio.csv")))
	if (ts) {
		write_df(res$timeseries, file.path(out, paste0(case$name, ".timeseries.csv")))
		write_df(disposition_summary_ts(res$timeseries), file.path(out, paste0(case$name, ".summary_ts.csv")))
	}
	if (!identical(case$args$method, "none")) {
		write_df(disposition_compute(ptf), file.path(out, paste0(case$name, ".de.csv")))
		write_df(suppressWarnings(disposition_summary(ptf)), file.path(out, paste0(case$name, ".summary.csv")))
	}
	if (is.null(case$data)) {
		write_df(case$trx, file.path(out, paste0(case$name, ".transactions.csv")))
		write_df(case$mkt, file.path(out, paste0(case$name, ".marketprices.csv")))
	}
	list(name = case$name, data = case$data, tz = case$tz, args = case$args, missing_price_warnings = n_missing)
}
manifest <- parallel::mclapply(cases, run_case, mc.cores = 6, mc.preschedule = FALSE)
failed <- vapply(manifest, inherits, logical(1), what = "try-error")
if (any(failed)) stop("Failed cases: ", paste(vapply(cases[failed], `[[`, "", "name"), collapse = ", "))

# single functions ------------------------------------------------------------
g <- expand.grid(
	portfolio_quantity = c(-10, 0, 10), portfolio_price = 5, transaction_quantity = c(4, 10, 15),
	transaction_price = c(4, 5, 7.3), transaction_type = c("B", "S"),
	allow_short = c(TRUE, FALSE), realized_only = c(TRUE, FALSE), stringsAsFactors = FALSE
)
g$transaction_quantity <- ifelse(g$transaction_type == "S", -1, 1) * g$transaction_quantity
t0 <- as.POSIXct("2021-01-04 09:00:00", tz = "UTC")
t1 <- as.POSIXct("2021-01-05 10:30:00", tz = "UTC")
t2 <- as.POSIXct("2021-01-07 12:00:00", tz = "UTC")
rows <- lapply(seq_len(nrow(g)), function(i) {
	r <- g[i, ]
	realized_compute(r$portfolio_quantity, r$portfolio_price, r$transaction_quantity, r$transaction_price,
									 r$transaction_type, t0, t1, t2, "X", r$allow_short, r$realized_only, "all")[, -1]
})
write_df(cbind(g, do.call(rbind, rows)), file.path(out, "grid_realized.csv"))

p <- expand.grid(portfolio_quantity = c(-10, 0, 10), portfolio_price = 5, market_price = c(4, 5, 7.3), allow_short = c(TRUE, FALSE))
rows <- lapply(seq_len(nrow(p)), function(i) {
	r <- p[i, ]
	paper_compute(r$portfolio_quantity, r$portfolio_price, r$market_price, t1, t2, "X", r$allow_short, "all")[, -1]
})
write_df(cbind(p, do.call(rbind, rows)), file.path(out, "grid_paper.csv"))

# difftime_financial, on local datetimes
set.seed(1)
d <- do.call(rbind, lapply(c("UTC", "America/New_York", "Asia/Kolkata"), function(tz) {
	from <- as.POSIXct("2021-03-01 00:00:00", tz = tz) + sample(0:(30 * 86400), 150)
	to <- from + sample(0:(20 * 86400), 150)
	hours <- list(c(8, 22), c(9, 17))[[sample(2, 1)]]
	data.frame(
		tz = tz, from = format(from, "%Y-%m-%dT%H:%M:%S"), to = format(to, "%Y-%m-%dT%H:%M:%S"),
		pre_market = hours[1], after_market = hours[2], units = sample(c("secs", "mins", "hours", "days", "weeks"), 150, replace = TRUE),
		res = NA_real_
	)
}))
for (i in seq_len(nrow(d))) {
	d$res[i] <- suppressWarnings(difftime_financial(
		as.POSIXct(d$from[i], format = "%Y-%m-%dT%H:%M:%S", tz = d$tz[i]),
		as.POSIXct(d$to[i], format = "%Y-%m-%dT%H:%M:%S", tz = d$tz[i]),
		d$pre_market[i], d$after_market[i], d$units[i]
	))
}
write_df(d[!is.na(d$res), ], file.path(out, "grid_difftime.csv"))

commit <- system2("git", c("-C", shQuote(pkg), "rev-parse", "HEAD"), stdout = TRUE)
dirty <- length(system2("git", c("-C", shQuote(pkg), "status", "--porcelain", "R", "data"), stdout = TRUE)) > 0
jsonlite::write_json(
	list(r_package_version = as.character(packageVersion("dispositionEffect")), r_package_commit = commit, r_package_modified = dirty, cases = manifest),
	file.path(out, "manifest.json"), auto_unbox = TRUE, pretty = TRUE, null = "null"
)
cat(length(cases), "cases exported from commit", commit, "\n")
