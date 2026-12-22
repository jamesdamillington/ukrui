# Zone sets in R (2026-12-22; wiki Validation, "Zones and the MAUP"). Each
# zone set names its zones in its own column (LSOA21CD, bng_ref, ...), set
# by the config's id_name. To stack results of several zone sets, each takes
# the columns zone_set and zone_id instead; from_zone_set() gives one set
# back under its own column name.

# Put a result of one zone set into the common form: zone_set added as the
# first column, and id_field renamed zone_id where it stands, so that
# from_zone_set() restores the result exactly (column order included).
with_zone_set <- function(result, zone_set, id_field) {
  if (!id_field %in% names(result)) {
    stop("Column ", id_field, " not found; the zone id column of zone set ", zone_set, ".")
  }
  result |>
    dplyr::rename(zone_id = dplyr::all_of(id_field)) |>
    dplyr::mutate(zone_set = .env$zone_set, .before = 1)
}

# The rows of one zone set from a stacked result, with zone_id renamed back
# to id_field and zone_set dropped: the inverse of with_zone_set().
from_zone_set <- function(results, zone_set, id_field) {
  rows <- results |> dplyr::filter(.data$zone_set == .env$zone_set)
  if (nrow(rows) == 0) stop("No rows for zone set ", zone_set, ".")
  rows |>
    dplyr::select(-"zone_set") |>
    dplyr::rename(!!id_field := "zone_id")
}
