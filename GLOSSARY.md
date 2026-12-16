# UK rural-urban interface

Terms for characterising the UK rural-urban interface (RUI) relevant to wildfire risk, from land cover data summarised to administrative zones.

## Language

### Land cover

**Built land**:
Land in LCM Urban (20) or Suburban (21).
_Avoid_: urban (alone), developed land

**Settlement**:
A connected patch of built land at or above a minimum area. The minimum is a parameter of an RUI definition, not a fixed value.
_Avoid_: urban area, town, built-up area (OS uses this for a different product)

**Vegetation**:
Non-built land cover treated as potential vegetation fuel, as defined by a vegetation composite. LCM records land cover, not fuel properties (load, moisture, curing), so whether a class is fuel varies by season, notably arable and improved grassland.
_Avoid_: wildland (except when citing US WUI work), fuel (reserve for fuel attributes from a dedicated fuel dataset), natural areas, green space

**Vegetation composite**:
A named set of LCM classes treated as vegetation for one RUI definition: `veg_seminatural` (woodland, semi-natural grassland, bracken, heath, bog and wetland; a loose use of "semi-natural", since LCM woodland includes conifer plantations), `veg_no_arable` (semi-natural vegetation and improved grassland) or `veg_all` (arable as well). Contiguous cells of a composite form one patch whatever their class; class groups are labels on patches and edges, not separate patches.
_Avoid_: wildland composite, narrow/broad/broadest

**Structure**:
A mapped address point (OS Open UPRN): the unit for identifying isolated interface and intermix and for placing exposure. Distinct from built land.
_Avoid_: building, property, dwelling (unless residential classification is applied)

### Interface

**Surface spread**:
Fire moving through contiguous vegetation on the ground. Mapped water, rock and sediment (LCM 12-18) are barriers to it; NoData is not.
_Avoid_: fire spread (alone)

**Spotting**:
Ignition by embers carried ahead of the fire front, which can cross water and other gaps up to a spotting distance.
_Avoid_: ember spread, ember attack (unless referring to structures)

**Ember-producing vegetation**:
The subset of vegetation treated as a source of spotting. Which classes belong to it is a parameter of an RUI definition.
_Avoid_: high-risk vegetation

**Neighbourhood measure**:
A per-cell measure of what surrounds a 25 m cell (distance to settlement or vegetation, share of vegetation within a radius, size of the patch it belongs to), computed wall-to-wall before summarising to zones. The neighbourhood stage is the step that produces them.
_Avoid_: pixel stage, focal layer (focal share is one kind), neighbourhood as a synonym for zone or LSOA

**Urban edge**:
The boundary between a settlement and vegetation, for a given vegetation composite and minimum settlement size.
_Avoid_: urban-rural edge, wildland edge
