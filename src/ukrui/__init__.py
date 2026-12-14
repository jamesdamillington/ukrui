"""Raster stage of the UK rural-urban interface (RUI) pipeline.

Ports the R raster code (R/*.R) to numpy, one stage at a time; each port is
checked against the R outputs before the R file is deleted. Functions take
and return arrays and never write files.

Conventions shared by the modules (same meanings as the R code, different
encodings because numpy arrays have no NA for integers):
    - Masks are uint8: 1 = cell in the set, 0 = other valid cell,
      MASK_NODATA (255) = NoData.
    - Patch ids are int32: 1..n on patch cells, 0 on every other cell
      (NoData included), where R uses NA.
    - Patch attributes (e.g. area) are float32, NaN off patch cells.
"""

MASK_NODATA = 255
