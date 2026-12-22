# Tests for R/io.R. Each test writes small input files to a temporary
# directory, then reads them back with the project functions.

# Write a 3-band raster shaped like an LCM file (class, probability, purity),
# with 0 as NoData as in the UKCEH source files. Returns the file path.
write_test_lcm <- function(n_bands = 3) {
  path <- tempfile(fileext = ".tif")
  class_raster <- make_test_class_raster()
  bands <- rep(list(class_raster), n_bands) |> terra::rast()

  bands |>
    terra::subst(NA, 0) |>
    terra::writeRaster(path, datatype = "INT1U", NAflag = 0)
  path
}

# ---- read_lcm ---------------------------------------------------------------

test_that("read_lcm names the three LCM bands", {
  lcm <- read_lcm(write_test_lcm())

  expect_s4_class(lcm, "SpatRaster")
  expect_equal(names(lcm), c("class", "probability", "purity"))
})

test_that("read_lcm reads NoData (0) as NA", {
  lcm <- read_lcm(write_test_lcm())
  class_values <- terra::values(lcm[["class"]])

  expect_equal(sum(is.na(class_values)), 2)
  expect_false(any(class_values == 0, na.rm = TRUE))
})

test_that("read_lcm errors when band count does not match band names", {
  expect_error(read_lcm(write_test_lcm(n_bands = 2)), "Expected 3 bands")
})

# ---- read_run_config ----------------------------------------------------------

# Write a minimal config with two runs and one class grouping. Returns the path.
write_test_config <- function() {
  path <- tempfile(fileext = ".yml")
  list(
    default_run = "run_a",
    paths = list(derived_dir = "derived", output_dir = "out"),
    runs = list(
      run_a = list(lcm_year = 2022L, class_grouping = "g1", zone_sets = list("zones"),
                   primary_zone_set = "zones"),
      run_b = list(lcm_year = 2015L, class_grouping = "g1", zone_sets = list("zones"),
                   primary_zone_set = "zones"),
      run_bad = list(lcm_year = 2022L, class_grouping = "missing", zone_sets = list("zones"),
                     primary_zone_set = "zones")
    ),
    zone_sets = list(zones = list(source = "polygons", path = "zones.shp", id_field = "zone_id")),
    class_groupings = list(
      g1 = list(
        class_groups = list(a = 1:2, b = 3L),
        composite_groups = list(ab = c("a", "b"))
      )
    ),
    neighbourhood = list(barrier_groups = "b", reach_distance_m = c(75L, 100L))
  ) |>
    yaml::write_yaml(path)
  path
}

test_that("read_run_config uses the default run when none is given", {
  config <- read_run_config(write_test_config())

  expect_equal(config$run_name, "run_a")
  expect_equal(config$lcm_year, 2022L)
})

test_that("read_run_config returns the requested run with its class grouping", {
  config <- read_run_config(write_test_config(), run = "run_b")

  expect_equal(config$run_name, "run_b")
  expect_equal(config$lcm_year, 2015L)
  expect_equal(config$output_dir, "out")
  expect_equal(config$class_groups, list(a = 1:2, b = 3L))
  expect_equal(config$composite_groups, list(ab = c("a", "b")))
  expect_equal(config$neighbourhood$reach_distance_m, c(75L, 100L))
})

test_that("read_run_config errors on unknown runs or class groupings", {
  path <- write_test_config()

  expect_error(read_run_config(path, run = "run_z"), "Run 'run_z' not found")
  expect_error(read_run_config(path, run = "run_bad"), "grouping 'missing' not found")
})

test_that("the project config's default run has the settings the pipeline needs", {
  config <- testthat::test_path("..", "..", "config", "config.yml") |>
    read_run_config()

  expect_true(all(
    c("run_name", "lcm_year", "lcm_path", "lcm_scheme", "zone_sets",
      "primary_zone_set", "derived_dir", "output_dir", "class_groups",
      "composite_groups", "neighbourhood") %in% names(config)
  ))
  expect_equal(names(config$zone_sets), c("lsoa", "bng_1km", "bng_500m")) # the run's order
  expect_equal(config$zone_sets$lsoa$id_name, "LSOA21CD")
})

# ---- resolve_zone_sets ---------------------------------------------------------

test_zone_sets <- list(
  lsoa = list(source = "polygons", path = "lsoa.shp", id_field = "CODE", id_name = "LSOA21CD"),
  oa = list(source = "polygons", path = "oa.shp", id_field = "OA21CD"),
  sq = list(source = "bng_squares", size_m = 500L)
)

test_that("resolve_zone_sets keeps the run's order and fills in id names", {
  sets <- resolve_zone_sets(test_zone_sets, c("sq", "oa", "lsoa"), "lsoa")

  expect_equal(names(sets), c("sq", "oa", "lsoa"))
  expect_equal(sets$sq$id_name, "bng_ref") # the default for squares
  expect_equal(sets$oa$id_name, "OA21CD") # polygons default to their id_field
  expect_equal(sets$lsoa$id_name, "LSOA21CD") # a given id_name is kept
})

test_that("resolve_zone_sets refuses unknown or repeated sets and a missing primary set", {
  expect_error(resolve_zone_sets(test_zone_sets, c("lsoa", "msoa"), "lsoa"), "Unknown zone sets")
  expect_error(resolve_zone_sets(test_zone_sets, c("lsoa", "lsoa"), "lsoa"), "twice")
  expect_error(resolve_zone_sets(test_zone_sets, "sq", "lsoa"), "primary_zone_set")
  expect_error(resolve_zone_sets(list(h = list(source = "hexagons")), "h", "h"), "unknown source")
})

test_that("the project config's neighbourhood settings name known groups and composites", {
  config <- testthat::test_path("..", "..", "config", "config.yml") |>
    read_run_config()
  settings <- config$neighbourhood

  expect_true(settings$built_composite %in% names(config$composite_groups))
  expect_true(all(settings$vegetation_composites %in% names(config$composite_groups)))
  expect_true(all(settings$barrier_groups %in% names(config$class_groups)))
  expect_true(all(unlist(settings$ember_sets) %in% names(config$class_groups)))
})
