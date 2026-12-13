# Tests for R/clip.R. Synthetic squares and 25 m rasters on British National
# Grid (EPSG:27700).

# An sf square from xmin, ymin to xmax, ymax.
square <- function(xmin, ymin, xmax, ymax, crs = 27700) {
  sf::st_polygon(list(rbind(
    c(xmin, ymin), c(xmax, ymin), c(xmax, ymax), c(xmin, ymax), c(xmin, ymin)
  ))) |>
    sf::st_sfc(crs = crs)
}

test_that("study_area dissolves touching polygons into one", {
  boundaries <- sf::st_sf(
    id = c("a", "b"),
    geometry = c(square(0, 0, 100, 100), square(100, 0, 200, 100))
  )

  area <- study_area(boundaries, name = "test")

  expect_equal(nrow(area), 1)
  expect_equal(area$name, "test")
  expect_equal(as.numeric(sf::st_area(area)), 200 * 100)
})

test_that("buffer_study_area grows the area by the buffer distance", {
  area <- sf::st_sf(name = "a", geometry = square(0, 0, 100, 100))

  buffered <- buffer_study_area(area, buffer_m = 10)

  # Bounding box grows by exactly 10 m on every side.
  expect_equal(as.numeric(sf::st_bbox(buffered)), c(-10, -10, 110, 110))
  expect_equal(buffer_study_area(area, 0) |> sf::st_area(), sf::st_area(area))
})

test_that("buffer_study_area refuses longitude/latitude and negative buffers", {
  area <- sf::st_sf(name = "a", geometry = square(0, 0, 1, 1, crs = 4326))
  expect_error(buffer_study_area(area, 10), "projected CRS")

  area_bng <- sf::st_sf(name = "a", geometry = square(0, 0, 100, 100))
  expect_error(buffer_study_area(area_bng, -1), "zero or positive")
})

test_that("clip_raster masks cells outside the area, on the source grid", {
  # 4x4 raster, cells 25 m, x and y from 0 to 100, values 1-16 by row.
  classes <- raster_from_matrix(matrix(1:16, nrow = 4, byrow = TRUE))

  # L-shape: the bottom half plus the top-left quarter. Its bounding box is
  # the whole raster, so only the mask removes the top-right quarter. No
  # edge passes through a cell centre.
  l_shape <- sf::st_sf(
    id = 1:2,
    geometry = c(square(0, 0, 100, 50), square(0, 50, 50, 100))
  ) |>
    study_area()

  clipped <- clip_raster(classes, l_shape)

  expect_equal(as.vector(terra::ext(clipped)), c(xmin = 0, xmax = 100, ymin = 0, ymax = 100))
  expect_equal(terra::res(clipped), c(25, 25))
  expect_equal(as_grid(clipped), matrix(c(
     1,  2, NA, NA,
     5,  6, NA, NA,
     9, 10, 11, 12,
    13, 14, 15, 16
  ), nrow = 4, byrow = TRUE))
})

test_that("clip_raster crops to a smaller area and keeps every band", {
  lcm <- c(
    raster_from_matrix(matrix(1:16, nrow = 4, byrow = TRUE)),
    raster_from_matrix(matrix(101:116, nrow = 4, byrow = TRUE))
  )
  names(lcm) <- c("class", "probability")

  # Square over the two middle columns of the top two rows, not on cell
  # edges: the crop snaps outwards to whole cells.
  area <- sf::st_sf(name = "a", geometry = square(30, 55, 70, 95))

  clipped <- clip_raster(lcm, area)

  expect_equal(names(clipped), c("class", "probability"))
  expect_equal(as.vector(terra::ext(clipped)), c(xmin = 25, xmax = 75, ymin = 50, ymax = 100))
  expect_equal(as_grid(clipped[["class"]]), matrix(c(2, 3, 6, 7), nrow = 2, byrow = TRUE))
  expect_equal(as_grid(clipped[["probability"]]), matrix(c(102, 103, 106, 107), nrow = 2, byrow = TRUE))
})

test_that("clip_raster refuses an area in another CRS", {
  classes <- raster_from_matrix(matrix(1:4, nrow = 2))
  area <- sf::st_sf(name = "a", geometry = square(0, 0, 1, 1, crs = 4326))

  expect_error(clip_raster(classes, area), "different CRS")
})

test_that("select_zones takes zones whose surface point is inside the area", {
  zones <- sf::st_sf(
    code = c("inside", "sliver", "outside"),
    geometry = c(
      square(0, 0, 100, 100),
      square(100, 0, 200, 100),
      square(300, 0, 400, 100)
    )
  )
  # The area covers the first zone and overlaps the second by 5 m only, as
  # boundaries from different sources would.
  area <- sf::st_sf(name = "a", geometry = square(-1, -1, 105, 101))

  selected <- select_zones(zones, area)

  expect_equal(selected$code, "inside")
  # Attributes and geometry are returned unchanged.
  expect_equal(names(selected), names(zones))
})

test_that("select_zones refuses zones in another CRS", {
  zones <- sf::st_sf(code = "a", geometry = square(0, 0, 1, 1, crs = 4326))
  area <- sf::st_sf(name = "a", geometry = square(0, 0, 100, 100))

  expect_error(select_zones(zones, area), "different CRS")
})
