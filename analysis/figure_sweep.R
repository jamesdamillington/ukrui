# Figures of sweep v1 from the tables of analysis/sweep_summary.R. Runs on
# the laptop from the copied CSVs (no targets store needed):
#   Rscript analysis/figure_sweep.R outputs/england_rui_2022/sweep_summary
#
# Writes to <summary dir>/figures/:
#   reach.png         area of each RUI type against reach d, the other
#                     swept parameters at their defaults (line) and the
#                     range over all their combinations (band); composite x
#                     kind panels.
#   effects_<kind>.png  per parameter, the area as a percentage change from
#                     the default definition when only that parameter
#                     changes (one at a time): a bar from the smallest to
#                     the largest swept value, value labels at the ends.
#   zone_spread.png   per zone set: zones where at least one definition
#                     allocates a type, and strict and average agreement
#                     between definitions in those zones.
#
# Colours: RUI types in their own colours (type_colours); everything else
# (zone sets) in magma, trimmed at both ends so no colour is near-black or
# near-white on the white background. Zone sets are ordered by typical zone
# size (500 m squares, 1 km squares, LSOAs) and also get shapes as a second
# channel.

library(ggplot2)

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) stop("Give the sweep_summary directory, e.g. outputs/england_rui_2022/sweep_summary")
summary_dir <- args[[1]]
figure_dir <- file.path(summary_dir, "figures")
dir.create(figure_dir, showWarnings = FALSE)

type_labels <- c(island = "Island", isolated = "Isolated", intermix = "Intermix", classic = "Classic")
# RUI type colours, as analysis/figure_rui_types.py and qgis/rui_types.qml
# (validated for colour-vision deficiency, all pairs; decided 2026-12-23).
type_colours <- c(Island = "#6a4ce2", Isolated = "#00b894", Intermix = "#f2a600", Classic = "#ec4647")
# Discrete magma scales; begin/end trim the darkest and lightest ends.
magma_colour <- function(...) scale_colour_viridis_d(option = "magma", begin = 0.15, end = 0.8, ...)
composite_labels <- c(
  veg_seminatural = "Semi-natural", veg_no_arable = "+ improved grassland", veg_all = "+ arable"
)
parameter_labels <- c(
  reach_m = "Reach d (m)", min_settlement_ha = "Classic min. settlement S (ha)",
  enclosure_min = "Island enclosure", share_min = "Intermix vegetation share"
)

# not_rui is a diagnostic only (CLAUDE.md, 2026-12-18), left out of figures.
tidy_labels <- function(data) {
  data |>
    dplyr::filter(.data$type != "not_rui") |>
    dplyr::mutate(
      type = factor(type_labels[.data$type], levels = type_labels),
      composite = factor(composite_labels[.data$composite], levels = composite_labels),
      kind = stringr::str_to_sentence(.data$kind)
    )
}

theme_sweep <- theme_minimal(base_size = 10) +
  theme(
    panel.grid.minor = element_blank(),
    panel.grid.major = element_line(colour = "#e7e7e7", linewidth = 0.3),
    axis.text = element_text(colour = "#666666"),
    strip.text = element_text(face = "bold", hjust = 0),
    legend.position = "top"
  )

# ---- Area against reach d ----------------------------------------------------
totals <- readr::read_csv(file.path(summary_dir, "totals.csv"), show_col_types = FALSE)
effects <- readr::read_csv(file.path(summary_dir, "effects.csv"), show_col_types = FALSE)

reach <- effects |>
  dplyr::filter(.data$parameter == "reach_m") |>
  tidy_labels()

reach_plot <- ggplot(reach, aes(x = .data$value, colour = .data$type, fill = .data$type)) +
  geom_ribbon(aes(ymin = .data$min_ha / 1000, ymax = .data$max_ha / 1000), alpha = 0.15, colour = NA) +
  geom_line(aes(y = .data$one_at_a_time_ha / 1000), linewidth = 0.7) +
  geom_point(aes(y = .data$one_at_a_time_ha / 1000), size = 1.5) +
  scale_x_continuous(breaks = c(25, 50, 100, 250, 500), trans = "log10") + # 75 and 125 shown as points only
  scale_colour_manual(values = type_colours, name = NULL) +
  scale_fill_manual(values = type_colours, name = NULL) +
  facet_grid(kind ~ composite, scales = "free_y") +
  labs(
    x = "Reach d (m, log scale)", y = "Area (thousand ha)",
    subtitle = "Line: other parameters at defaults. Band: range over all their combinations."
  ) +
  theme_sweep
ggsave(file.path(figure_dir, "reach.png"), reach_plot, width = 9, height = 5.5, dpi = 200, bg = "white")

# ---- One-at-a-time effects ---------------------------------------------------
# Percentage change from the default definition's area; the bar spans the
# smallest and largest values reached by that parameter's swept values.
effect_ranges <- effects |>
  dplyr::group_by(.data$composite, .data$kind, .data$type, .data$parameter) |>
  dplyr::mutate(default_ha = .data$one_at_a_time_ha[.data$value == .data$default][1]) |>
  dplyr::summarise(
    low = min(.data$one_at_a_time_ha / .data$default_ha - 1),
    high = max(.data$one_at_a_time_ha / .data$default_ha - 1),
    .groups = "drop"
  ) |>
  tidy_labels() |>
  dplyr::mutate(parameter = factor(parameter_labels[.data$parameter], levels = rev(parameter_labels)))

for (kind_name in unique(effect_ranges$kind)) {
  data <- dplyr::filter(effect_ranges, .data$kind == kind_name)
  plot <- ggplot(data, aes(y = .data$parameter, colour = .data$type)) +
    geom_vline(xintercept = 0, colour = "#c2c2c2") +
    geom_segment(aes(x = .data$low, xend = .data$high), linewidth = 2.5, lineend = "round") +
    # Labels only where the change rounds to at least 1%.
    geom_text(aes(x = .data$high, label = scales::percent(.data$high, accuracy = 1)),
              data = dplyr::filter(data, .data$high >= 0.005),
              hjust = -0.2, size = 2.6, colour = "#191919") +
    geom_text(aes(x = .data$low, label = scales::percent(.data$low, accuracy = 1)),
              data = dplyr::filter(data, .data$low <= -0.005),
              hjust = 1.2, size = 2.6, colour = "#191919") +
    # One x scale for all panels, so bars compare across types and composites.
    scale_x_continuous(labels = scales::percent, breaks = seq(0, 10, by = 2), expand = expansion(add = c(2, 2))) + # room for end labels
    scale_colour_manual(values = type_colours, guide = "none") +
    facet_grid(type ~ composite) +
    labs(
      x = "Change in area from the default definition (one parameter at a time)", y = NULL,
      subtitle = sprintf("%s area. Defaults: d 100 m, S 50 ha, enclosure 0.75, share 60%%.", kind_name)
    ) +
    theme_sweep +
    theme(strip.text.y = element_text(angle = 0, hjust = 0))
  ggsave(file.path(figure_dir, sprintf("effects_%s.png", tolower(kind_name))), plot,
         width = 10, height = 6.5, dpi = 200, bg = "white")
}

# ---- Agreement within zones, by zone set --------------------------------------
# Three measures side by side (columns), composite x kind as rows:
#   zones with the type: zones where at least one definition gives the type
#     area, as a share of all zones (count as a label);
#   strict agreement: of those zones, the share where every definition does;
#   average agreement: of those zones, the mean share of definitions that do.
zone_set_labels <- c(bng_500m = "500 m squares", bng_1km = "1 km squares", lsoa = "LSOAs")
measure_labels <- c(
  share_zones_any = "Zones where at least one definition\nallocates the type (% of all zones)",
  share_zones_all = "Strict agreement: zones where every\ndefinition allocates the type (% of zones\nwhere at least one definition does)",
  mean_agreement = "Average agreement: % of definitions\nallocating the type (mean over zones\nwhere at least one definition does)"
)

spread <- readr::read_csv(file.path(summary_dir, "zone_spread.csv"), show_col_types = FALSE) |>
  tidy_labels() |>
  dplyr::mutate(
    zone_set = factor(zone_set_labels[.data$zone_set], levels = zone_set_labels),
    type = factor(.data$type, levels = rev(levels(.data$type))) # first type at the top
  ) |>
  tidyr::pivot_longer(names(measure_labels), names_to = "measure", values_to = "share") |>
  dplyr::mutate(
    measure = factor(measure_labels[.data$measure], levels = measure_labels),
    # Count label only in the first column (zones with the type).
    label = dplyr::if_else(.data$measure == measure_labels[["share_zones_any"]],
                           scales::comma(.data$n_zones_any), NA_character_)
  )

# Each zone set on its own line within a type (offset y), so points and
# count labels do not overlap.
type_levels <- levels(spread$type)
spread <- dplyr::mutate(spread, y = as.numeric(.data$type) + (2 - as.numeric(.data$zone_set)) * 0.25)

spread_plot <- ggplot(spread, aes(x = .data$share, y = .data$y)) +
  geom_point(aes(colour = .data$zone_set, shape = .data$zone_set), size = 1.8) +
  geom_text(aes(label = .data$label), size = 2, hjust = -0.25, colour = "#191919", na.rm = TRUE) +
  scale_x_continuous(labels = scales::percent, limits = c(0, 1.15), breaks = seq(0, 1, 0.25)) +
  scale_y_continuous(breaks = seq_along(type_levels), labels = type_levels) +
  magma_colour(name = NULL) +
  scale_shape_manual(values = c(16, 17, 15), name = NULL) +
  facet_grid(composite + kind ~ measure, switch = "x") +
  labs(x = NULL, y = NULL) +
  theme_sweep +
  theme(
    panel.grid.major.y = element_blank(),
    strip.placement = "outside",
    strip.text.x = element_text(face = "plain", size = 8, hjust = 0.5),
    strip.text.y = element_text(angle = 0, hjust = 0)
  )
ggsave(file.path(figure_dir, "zone_spread.png"), spread_plot, width = 10, height = 10, dpi = 200, bg = "white")

message("Wrote ", figure_dir)
