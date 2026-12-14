# Explicit file writers for R analysis outputs (rasters are written by the
# Python pipeline). Analytical functions elsewhere return objects; only the
# functions here write to disk. Each returns the path it wrote, so it can
# be tracked as a file output in a pipeline.

# Write a zone-level table (e.g. class fractions per LSOA) to CSV,
# creating the output directory if needed.
write_zone_table <- function(zone_table, path) {
  if (inherits(zone_table, "sf")) {
    stop("zone_table is an sf object; drop geometry before writing to CSV.")
  }

  dir.create(dirname(path), recursive = TRUE, showWarnings = FALSE)
  zone_table |> readr::write_csv(path)
  path
}
