# Tests for R/zone_sets.R: results of several zone sets stacked and taken
# apart again.

lsoa <- tibble::tibble(composite = "veg", LSOA21CD = c("E01", "E02"), area_ha = c(1, 2))
squares <- tibble::tibble(composite = "veg", bng_ref = "TQ3080", area_ha = 4)

test_that("with_zone_set adds zone_set first and renames the id column where it stands", {
  result <- with_zone_set(lsoa, "lsoa", "LSOA21CD")

  expect_equal(names(result), c("zone_set", "composite", "zone_id", "area_ha"))
  expect_equal(result$zone_set, c("lsoa", "lsoa"))
  expect_equal(result$zone_id, c("E01", "E02")) # the LSOA codes, renamed
  expect_error(with_zone_set(lsoa, "bng_1km", "bng_ref"), "bng_ref not found")
})

test_that("results of different zone sets stack and come apart unchanged", {
  stacked <- dplyr::bind_rows(
    with_zone_set(lsoa, "lsoa", "LSOA21CD"),
    with_zone_set(squares, "bng_1km", "bng_ref")
  )

  expect_equal(nrow(stacked), 3) # two LSOAs and one square
  expect_identical(from_zone_set(stacked, "lsoa", "LSOA21CD"), lsoa) # exactly as before, column order too
  expect_equal(from_zone_set(stacked, "bng_1km", "bng_ref")$bng_ref, "TQ3080")
  expect_error(from_zone_set(stacked, "bng_500m", "bng_ref"), "No rows for zone set bng_500m")
})
