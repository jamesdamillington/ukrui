---
id: 01M8RE8DSK1BDPQ67SSWPNRMJZ
order: 3000
status: current
summary: Input datasets, choices made about each, and known unknowns.
paths:
  - src/ukrui/io.py
  - src/ukrui/clip.py
  - config/**
---
The inputs to the pipeline, the choices made about each, and what is still unknown. File paths, run settings and class groupings are in `config/config.yml` and are not repeated here. Terms are used as defined in the [Glossary](Overview/Glossary.md "id=01MABVS8VKAV81ZRJAXC51DGZR").

## Data sources and licences

Every dataset the project uses, with its licence and canonical source (checked 2026-12-15). Detail on each is in the sections below.

**In use**

| Dataset | Used for | Licence | Source |
| --- | --- | --- | --- |
| UKCEH LCM 2022, 25 m raster, GB | land cover | UKCEH LCM raster licence | [EIDC](https://doi.org/10.5285/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39 "cite") |
| LSOA 2021 boundaries (BFC), England | zones | OGL v3.0 | [data.gov.uk](https://www.data.gov.uk/dataset/c7eb7c04-bff2-46dd-a39a-c1e69ba75523/bfc-2021-lower-layer-super-output-area-boundary "cite") |
| Fire and Rescue Authorities, Dec 2022 (BFC) | study extent | OGL v3.0 | [ONS Geoportal](https://geoportal.statistics.gov.uk/datasets/510fef2e6d0c4cd8a2649b73a3c7287f/ "cite") |
| OS Open Roads, Oct 2026 | major roads | OGL v3.0 | [Ordnance Survey](https://www.ordnancesurvey.co.uk/products/os-open-roads "cite") |
| Census 2021 TS001 usual residents, LSOA | town size check | OGL v3.0 | Nomis bulk download |
| Rural Urban Classification 2021, LSOA | isolated rule check | OGL v3.0 | ONS |
| ONS Built Up Areas 2022 (BGG), GB | roads diagnostic | OGL v3.0 | [ONS Geoportal](https://geoportal.statistics.gov.uk/datasets/ons::built-up-areas-december-2022-boundaries-gb-bgg/about "cite") |
| Schug et al. global WUI map, Europe tiles | Schug-style benchmark | CC BY 4.0 | [Zenodo](https://doi.org/10.5281/zenodo.7941460 "cite") |
| GHS-SMOD R2023A, epoch 2020, 1 km | setting axis check | CC BY 4.0 (to confirm) | [Copernicus GHSL](https://human-settlement.emergency.copernicus.eu/datasets.php "cite") |

**Planned, not yet downloaded**

| Dataset | Used for | Licence | Source |
| --- | --- | --- | --- |
| Home Office outdoor fires, incident level (expanded) | fire outcomes, England | OGL v3.0 | [GOV.UK](https://www.gov.uk/government/statistics/outdoor-fires-in-england-incident-level-dataset-expanded "cite") |
| LFB incident records | fire outcomes, London | OGL v2.0 | [London Datastore](https://data.london.gov.uk/dataset/london-fire-brigade-incident-records-em8xy "cite") |
| LFB mobilisation records | appliance-hours, London | OGL v2.0 | [London Datastore](https://data.london.gov.uk/dataset/london-fire-brigade-mobilisation-records-24r65 "cite") |

GHS-SMOD (degree of urbanisation, 1 km cells in Mollweide, EPSG:54009) was downloaded on 2026-12-22 as 4 tiles (R3-R4, C18-C19) to `data/GHSL/GHS_SMOD_E2020_1km/`, on the laptop only so far; its cells are to become a zone set of their own (see [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"), Zones and the MAUP). [What licence covers GHS-SMOD R2023A?]{open by="James Millington" email=james.millington@kcl.ac.uk} The GHSL site was offline until 3 January 2027 when this was raised (2026-12-22); to check on 4 January. OS Open UPRN, IMD and further Census 2021 tables are planned too (see below); their licence and source are to be added when they are downloaded. Source links for the Census table and the RUC file are still to be added.

**LCM is not open data.** The UKCEH licence ([terms](https://eidc.ac.uk/licences/lcm-raster/plain "cite"), checked 2026-12-15) allows personal or non-commercial use only; commercial use needs a UKCEH reseller agreement. The data may not be put on any internet site or passed to third parties, and must be deleted if the licence ends. Publications and reports based on it may be shared, including online. Derived products are allowed for non-commercial use if they cannot substitute for LCM and access to them is limited by a non-commercial licence, which bears on publishing RUI rasters or LSOA tables derived from LCM: [Can the RUI layers and LSOA summaries derived from LCM be published openly under the UKCEH licence, and in what form?]{open by="James Millington" email=james.millington@kcl.ac.uk} Every image of the data must carry "Data owned by UK Centre for Ecology & Hydrology, © Database Right/Copyright UKCEH", and research outputs must cite the dataset: Marston, C.G.; Morton, R.D.; O'Neil, A.W.; Rowland, C.S. (2024). Land Cover Map 2022 (25m rasterised land parcels, GB). NERC EDS Environmental Information Data Centre. https://doi.org/10.5285/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39

**Attribution for the OGL data.** ONS boundaries: "Source: Office for National Statistics licensed under the Open Government Licence v.3.0" and "Contains OS data © Crown copyright and database right [year]" ([ONS licences](https://www.ons.gov.uk/methodology/geography/licences "cite")). OS OpenData (OS Open Roads, and OS Open UPRN when used): "Contains OS data © Crown copyright and database right [year]" ([OS copyright acknowledgements](https://www.ordnancesurvey.co.uk/customers/public-sector/public-sector-licensing/copyright-acknowledgments "cite")). The London Datastore lists the LFB records under OGL v2.0, not v3.0.

## UKCEH Land Cover Map (LCM)

A 25 m raster with the 21-class scheme (UKCEH 2021/2022 class codes). Band 1 is the class, band 2 the per-parcel probability (0-100) and band 3 the parcel purity (0-100); NoData is 0. Probability and purity are carried through to zone summaries as indicators of classification uncertainty. Phase 2 years: 2007, 2015, 2019 and 2022. Codes, names and provisional groups are listed in the [LCM class key](Data/LCM%20class%20key.md "id=01M8RF3ABE2Z9RF0SPZYD3F7N7").

[LCM 2022 is the starting year, chosen to capture the landscape at the time of the 2022 London fires (Wennington, Dagenham).]{decided by="James Millington" over="a year matched to the LSOA 2021 boundaries"}

[Built land is LCM Urban (20) and Suburban (21).]{decided by="James Millington"} By BAP definition the Built-up Areas and Gardens habitat behind 20 and 21 also includes urban parkland, gardens, allotments and waste and derelict ground, while amenity grassland goes to Improved grassland (4) ([LCM2022 product documentation](https://catalogue.ceh.ac.uk/documents/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39 "cite"), Appendix 2, read 2026-12-02; copy in `docs/pdfs/`). LCM classifies by spectral signature, so large vegetated sites probably still map as vegetation, but some vegetation (gardens, overgrown derelict land, park edges) sits inside the built classes. [The LCM built classes are used as they are; separating vegetated land from 20/21 with OS data is left to a later iteration (e.g. if UrbanFLAME is funded).]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-02 over="OS Open Greenspace to remove parks and allotments from 20/21"}

Other LCM limits that bear on the vegetation classes (same documentation, Appendices 1 and 4): the land parcels behind the 25 m product have a 0.5 ha minimum mappable unit, and linear features (hedgerows, verges, embankments) are not classified, so they disappear into the surrounding class. Improved grassland is correct for 74% of validation points mapped as class 4 (about a tenth are arable), and Heather grassland for 51%; these GB-wide figures may not hold on the London fringe.

[LCM 2022 is used for all Phase 1 incident years, as a known limitation; Phase 2 uses year-matched LCM (2007, 2015, 2019, 2022).]{decided by="James Millington" on=2026-12-01} This was an open question until 2026-12-01.

The source is the UKCEH Land Cover Map 2022 25 m raster for Great Britain ([UKCEH EIDC](https://doi.org/10.5285/c9449bf5-b8f6-4a1c-b3eb-0d70575cba39 "cite"), added 2026-12-13), in `data/LCM/LCM2022-25m-GB/`: 28,000 x 52,000 cells on British National Grid with origin (0, 1,300,000), so any clip of it shares the London clip's cell grid. Study-area clips (London and South East, England) are cut from it by the pipeline (`src/ukrui/clip.py`; in R until 2026-12-14) rather than supplied separately. The file has no band names; the pipeline names its bands class, probability and purity. [Every raster, study area and zone layer must be in a projected CRS in metres with square, north-up cells, and the code stops otherwise rather than reprojecting.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-14 over="checking only that inputs share a CRS; reprojecting automatically"} (James Millington, in a Claude Code session, 2026-12-14.) Distances, buffers, focal radii and areas are all computed in metres from coordinates and cell sizes, so land cover from another source in degrees or feet would otherwise give wrong numbers without an error. Reprojecting a class raster involves choices (resampling method, grid alignment), so it is left to whoever adds a new source. The checks are in `src/ukrui/io.py` (`check_metric_crs()`, and `Grid`, which checks itself when created).

Observed (2026-11-30): the former London clip (`london_rui_2022`) is 8351 x 8017 cells. Two Essex LSOAs (E01021609, E01021943) have about 4% NoData; it is a tidal channel strip and needs no action. NoData must be handled explicitly in cell-level layers so such strips are not treated as non-built.

## LSOA 2021 boundaries

England LSOA 2021 polygons, keyed on `LSOA21CD`. They are the reporting unit, not the classification unit: see [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5").

[Zones use the full-resolution, coastline-clipped (BFC) LSOA 2021 boundaries.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-13 over="the super-generalised (BSC) boundaries used so far"} The BSC set is simplified to about 200 m (a median of 8 vertices per England LSOA), which is coarse against 25 m cells and reach distances of 75-125 m, and 225 England LSOAs are under 5 ha. BFC also matches the FRS boundaries. The England file (33,755 LSOAs, British National Grid) is `data/Boundaries/LSOA_2021/BFC_2021_LSOA_Boundary_England.shp` ([data.gov.uk](https://www.data.gov.uk/dataset/c7eb7c04-bff2-46dd-a39a-c1e69ba75523/bfc-2021-lower-layer-super-output-area-boundary "cite"), added 2026-12-13); its code field is `CODE`, not `LSOA21CD`. The pipeline selects each run's zones from it (point on surface inside the study area) and renames `CODE` to `LSOA21CD` (config `zone_id_name`), so outputs keep `LSOA21CD`. The `london_se_rui_2022` (9,701 LSOAs) and `england_rui_2022` (33,755 LSOAs) runs both use the BFC file. The earlier `london_rui_2022` run (BSC London clip, 8,569 LSOAs) is superseded.

The 2021 Rural Urban Classification (RUC) of LSOAs is a possible ignition-pressure covariate and a check on results. It is already used to check the isolated interface rule: the town size and where isolated settlement falls among the RUC classes (`analysis/town_size.py`, 2026-12-16; file `data/Boundaries/LSOA_2021/LSOA_2021_England_BSC_V4_to_Rural_Urban_Classification.shp`). It is also a candidate source for the settlement setting axis (see [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")).

[The first test area (London SE) is Greater London plus the fire and rescue service (FRS) areas that border it, rather than a list of counties.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-13 over="the Home Counties ring; the ring plus Sussex, Bedfordshire and Oxfordshire"} [JM](https://console.nimbalyst.com/app/cite/claude-code/67ca57ad-90f8-4cae-a987-d3875f477543/answer/toolu_01X8LYuqSgL1tA57JghrRwxw%7E2 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-13T12:05:05.009Z ctx='answering Which surrounding counties should the Phase 1 extent include around Greater…' quote='Fire and rescue service areas'") FRS areas match how incident data are held and one candidate cross-validation block unit. The boundaries are the ONS Fire and Rescue Authorities (December 2022) full-resolution set ([ONS Open Geography Portal](https://geoportal.statistics.gov.uk/datasets/510fef2e6d0c4cd8a2649b73a3c7287f/ "cite"), added 2026-12-13), in `data/Boundaries/FRS/`: one file of London and the six services bordering it (Royal Berkshire, Buckinghamshire & Milton Keynes, Essex, Hertfordshire, Kent, Surrey), and one of all 44 English authorities, whose union serves as the England extent for clipping rasters. Until 2026-12-18 this area was called the Phase 1 extent; Phase 1 now covers all of England, with London SE as its first test area (see [Overview](Overview.md "id=01M8RE9GB6K98HBZERW81STD40")).

The earlier London run (`london_rui_2022`) did not cover this extent: it missed about 5,600 km2 of the 15,400 km2, mainly east Kent, west Berkshire and north Buckinghamshire (checked 2026-12-13). The `london_se_rui_2022` run, built since 2026-12-13, closes this gap. It clips the GB LCM to the FRS area plus 5 km and selects LSOAs from the BFC England file.

[Should 2013-2021 fire incidents be harmonised to 2021 LSOAs through a lookup, or should classification also be run on 2011 LSOAs for those years?]{open by="James Millington"}

## OS Open Roads

Road centrelines for GB, used in two ways since 2026-12-15: to stop major roads that LCM maps as built land from counting as settlement, and as one-cell barrier lines to surface spread (see [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5")). October 2026 release, ESRI shapefile format ([OS Data Hub](https://osdatahub.os.uk/downloads/open/OpenRoads "cite"), added 2026-12-15), unzipped to `data/infrastructure/oproad_essh_gb/data/` (3.2 GB). It comes as 52 tiles by 100 km grid square, each with `<sq>_RoadLink.shp` (centrelines) and `<sq>_RoadNode.shp`, plus `<sq>_MotorwayJunction.shp` in 20 squares; only `RoadLink` is used. EPSG:27700. Fields used: `class` (Motorway, A Road, B Road, ...), `formOfWay` (Collapsed Dual Carriageway, which covers most motorway, Dual Carriageway, Single Carriageway, Slip Road, Roundabout), `structure` (Road In Tunnel, to drop) and `trunkRoad`/`primary`. The TQ square (London) has 454,211 links: 775 motorway and 44,495 A road, 133 in tunnels. Road widths are not given, so a road becomes a band of cells of a chosen width either side of the centreline.

## Schug et al. global WUI map

The published 10 m global WUI map of [Schug et al. 2023](https://doi.org/10.1038/s41586-023-06320-0 "cite") ("Map of the global wildland-urban interface", version 1.1, [Zenodo](https://doi.org/10.5281/zenodo.7941460 "cite"), CC BY 4.0, checked 2026-12-22), for the Schug-style benchmark in [RUI definition](RUI%20definition.md "id=01M8RE8Z4H1BMXF4YRFGBN5CR5"). Europe is the file `EU.zip` (1.9 GB, downloaded 2026-12-22 to `data/Schug_WUI/`; on the local workstation, not the laptop). It holds 1,374 tiles `EU/X####_Y####/WUI.tif` of 10,000 x 10,000 cells at 10 m, Byte, NoData 255, plus a mosaic `EU/mosaic/WUI.vrt`. The class codes (0-8) are still to be read from the paper or the repository.

The tiles lie on a FORCE datacube grid in the EQUI7 Europe projection (azimuthal equidistant, centre 53N 24E). Neither the Zenodo record nor the authors' GitHub repository says where the tile numbering starts; the zip's `EU/datacube-definition.prj` does: projected origin x = 0, y = 9,900,000 m, tiles 100 km. Tile X####_Y#### runs from x = X x 100 km and down from y = 9,900 km - Y x 100 km, with rows counting down from the top; every tile name in the mosaic agrees with this (checked 2026-12-22).

[The tiles for a run are those overlapping the bounding box of its study area plus the 5 km clip buffer, read from the boundary file's header, not those intersecting the boundary itself.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-22 over="intersecting the dissolved, buffered full-resolution England boundary"} At 100 km tiles a box costs only a few extra edge tiles, and merging and buffering the full-resolution boundary is what took the laptop down. For England this gives 59 tiles, X0037-X0044 by Y0070-Y0078 (205 MB), including parts of Wales and southern Scotland; all-sea tiles are not in the zip. `analysis/schug_tiles.py` picks and extracts them from the local zip. The extracted tiles are in `data/Schug_WUI/EU/` on both machines.

## Census, deprivation and address data

Census 2021 and IMD profile who lives in each RUI type (RQ3) and act as ignition-pressure covariates in [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9"). [Socioeconomic variables are used for exposure profiling and as ignition-pressure covariates only; predicting the RUI from demographics is out of scope.]{decided by="James Millington"} Not yet in the pipeline.

[Structures (address points) come from OS Open UPRN, kept separate from LCM built land; residential counts for exposure come from Census 2021 households by Output Area, placed into RUI types by each Output Area's share of UPRNs; residential classification is an optional join from OS NGD Built Address.]{decided by="James Millington" email=james.millington@kcl.ac.uk on=2026-12-01 over="LCM built cells only; building footprints; AddressBase"} At 25 m LCM misses single houses and farmsteads, which define the isolated interface and much of intermix. AddressBase was ruled out because it reaches end of life on 29 November 2027; its stated replacement, the OS NGD Royal Mail Address feature type, has no classification, and OS points to the NGD Built Address feature type for that ([OS end-of-life notice](https://docs.os.uk/os-downloads/resources/product-resources/end-of-life-product-notices/end-of-life-notice-addressbase "cite"), checked 2026-12-01) [JM](https://console.nimbalyst.com/app/cite/claude-code/5507fa29-7aa2-4235-83cd-1ec93207c4b2/prompt/00741ddd-af4a-4e28-b3f4-9744f9456dc9 "by='James Millington' email=james.millington@kcl.ac.uk at=2026-12-01T10:06:13.335Z quote='This webpage indicates that AddressBase will reach end-of-life in 12 months time https://docs.os.uk/os-downloads/resources/product-resources/end-of-life-product-notices/end-of-life-notice-addressbase  How does that influence your recommendation?'"). Open UPRN as downloaded is a current snapshot, so it includes buildings put up after the 2013-2023 fires; the snapshot date is to be recorded in config.

- [Is OS Open UPRN affected by the AddressBase end of life? The notice does not mention it.]{open by="James Millington" email=james.millington@kcl.ac.uk}
- [Is OS NGD Built Address available for academic use through Digimap?]{open by="James Millington" email=james.millington@kcl.ac.uk}
- [Can archived Open UPRN releases be obtained to match fire years in Phase 2?]{open by="James Millington" email=james.millington@kcl.ac.uk}

Candidate supporting data, not yet adopted:

- [ONS Built Up Areas 2022](https://www.data.gov.uk/dataset/46fff29c-7836-4082-9495-99e87476d402/built-up-areas-december-2022-boundaries-gb-bgg "cite"): an alternative urban edge to LCM 20/21. Downloaded 2026-12-15 to `data/Boundaries/BUA_2022_GB/` and used so far only in the roads diagnostic (see [Major roads](RUI%20definition/Major%20roads.md "id=01M9WQKGMA4XNMJD61G587H7R5")).
- OS Open Greenspace: a possible split of improved grassland into amenity and agricultural, kept as a sensitivity test.

## Fire incidents

[Fire outcomes come in two tiers: England LSOA-year from the Home Office FoI IRS outdoor fires dataset (2013-2023), and London point-level from LFB incident and mobilisation records (2009-present).]{decided by="James Millington"}

**Home Office IRS outdoor fires (FoI).** Incident-level outdoor fires by LSOA with pumps, duration and a damage-area band; it has no wildfire definition ([Home Office](https://www.gov.uk/government/statistics/outdoor-fires-in-england-incident-level-dataset-expanded "cite")). Unknowns:

- [Which LSOA code version (2011 or 2021) does the IRS dataset use?]{open by="James Millington"}
- [What does the `_d` suffix mean in the pump and vehicle count fields?]{open by="James Millington"}
- [Can the damage-area bands stand in for the NFCC 1 ha criterion?]{open by="James Millington"}
- [Which OUTDOOR_LOCATION_TYPE and PropertyType values define a vegetation fire?]{open by="James Millington"}

**Fires missing from the IRS.** The IRS records only fires that fire and rescue services attend. Fires put out by land managers alone are missing, and no law requires a landowner to report a fire on their land (FC *Wildfire investigation project report*, April 2023). The FC asks for a cross-sector incident database "to provide a true picture of wildfire impact in England" (FC written evidence to the EFRA wildfire inquiry, CWR0180, 2026-05-14). The gap is likely largest on remote moorland and forest estates, so isolated interface may be under-recorded compared with other RUI types. Satellite burned area could help find such fires (see [Validation](Validation.md "id=01M8RE9855TFG4VYTWD7M9VMQ9")).

**London Fire Brigade.** Incident records with coordinates, property type, AddressQualifier and pump minutes ([London Datastore](https://data.london.gov.uk/dataset/london-fire-brigade-incident-records-em8xy "cite")), linked to per-appliance [mobilisation records](https://data.london.gov.uk/dataset/london-fire-brigade-mobilisation-records-24r65 "cite") for appliance-hours. LFB records no damage area, so the 1 ha criterion is unavailable for this tier.

- [How precise is AddressQualifier for outdoor fires?]{open by="James Millington"}

**Geocoded incidents beyond London.** Access to geocoded incident data from fire and rescue services outside LFB is likely to need a formal data-access agreement (James Millington, 2026-12-01). Until one is in place, the England tier is limited to the LSOA-level IRS FoI data.

**Reference fire sites.** Wennington and Dagenham (both 19 July 2022) and Wanstead Flats (16 July 2018) are held in `config/config.yml` as approximate start or centre points for visual checks. They are not a validation dataset: there are no burned-area perimeters.

[Which other 2022 fires should be added as reference sites?]{open by="James Millington" email=james.millington@kcl.ac.uk} Raised on 2026-12-18; James is looking for them. The Langdale fire (North Yorkshire, August 2025), cited in the FC evidence, is outside the 2013-2023 window.
