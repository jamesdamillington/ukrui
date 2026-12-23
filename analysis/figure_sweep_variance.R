# How much of the variation in total RUI area across sweep v1 comes from
# the vegetation composite and how much from each swept parameter. Runs on
# the laptop from analysis/sweep_summary.R's totals.csv:
#   Rscript analysis/figure_sweep_variance.R outputs/england_rui_2022/sweep_summary
#
# Method: the sweep is a full factorial (3 composites x 7 d x 3 S x 3
# enclosure x 4 intermix share = 756 definitions per kind and type), so it
# is balanced and an analysis of variance splits the total sum of squares
# of area exactly between terms, whatever their order. Kept apart: the five
# main effects and the composite x d interaction (expected large: adding
# land changes how much d reaches); every other interaction is pooled.
# Shares are of variation in area in ha, so a type whose area hardly varies
# can still show large shares; total_sd_ha in the CSV gives the scale.
#
# Writes to <summary dir>/:
#   variance_split.csv          kind, type, term, sum_sq, share, total_sd_ha
#   figures/variance_split.png  one stacked bar per kind and type

library(ggplot2)

args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 1) stop("Give the sweep_summary directory, e.g. outputs/england_rui_2022/sweep_summary")
summary_dir <- args[[1]]

term_labels <- c(
  composite = "Composite", reach_m = "Reach d", `composite:reach_m` = "Composite x d",
  min_settlement_ha = "Classic min. settlement S", enclosure_min = "Island enclosure",
  share_min = "Intermix vegetation share", other = "Other interactions"
)
type_labels <- c(island = "Island", isolated = "Isolated", intermix = "Intermix", classic = "Classic")

totals <- readr::read_csv(file.path(summary_dir, "totals.csv"), show_col_types = FALSE) |>
  dplyr::filter(.data$type != "not_rui") |> # diagnostic only
  dplyr::mutate(dplyr::across(c("composite", "reach_m", "min_settlement_ha", "enclosure_min", "share_min"),
                              factor))

# Sum of squares per term for one kind and type: all two-way interactions
# fitted; the residual holds the higher-order interactions (no replicates).
split_one <- function(data) {
  fit <- stats::aov(area_ha ~ (composite + reach_m + min_settlement_ha + enclosure_min + share_min)^2,
                    data = data)
  table <- summary(fit)[[1]]
  tibble::tibble(term = trimws(rownames(table)), sum_sq = table[["Sum Sq"]]) |>
    dplyr::mutate(term = dplyr::if_else(.data$term %in% names(term_labels), .data$term, "other")) |>
    dplyr::group_by(.data$term) |>
    dplyr::summarise(sum_sq = sum(.data$sum_sq), .groups = "drop") |>
    dplyr::mutate(share = .data$sum_sq / sum(.data$sum_sq), total_sd_ha = stats::sd(data$area_ha))
}

variance <- totals |>
  dplyr::group_by(.data$kind, .data$type) |>
  dplyr::group_modify(\(data, key) split_one(data)) |>
  dplyr::ungroup()
readr::write_csv(variance, file.path(summary_dir, "variance_split.csv"))

plot_data <- variance |>
  dplyr::mutate(
    term = factor(term_labels[.data$term], levels = rev(term_labels)),
    type = factor(type_labels[.data$type], levels = rev(type_labels)),
    kind = stringr::str_to_sentence(.data$kind),
    label = dplyr::if_else(.data$share >= 0.05, scales::percent(.data$share, accuracy = 1), NA_character_)
  )

plot <- ggplot(plot_data, aes(x = .data$share, y = .data$type, fill = .data$term)) +
  geom_col(width = 0.7, colour = "white", linewidth = 0.4) +
  geom_text(aes(label = .data$label), position = position_stack(vjust = 0.5), size = 2.6,
            colour = "white", na.rm = TRUE) +
  scale_x_continuous(labels = scales::percent, expand = expansion(mult = c(0, 0.02))) +
  scale_fill_viridis_d(option = "magma", begin = 0.1, end = 0.85, direction = -1, name = NULL,
                       guide = guide_legend(reverse = TRUE, nrow = 1)) +
  facet_wrap(~kind, ncol = 1) +
  labs(
    x = "Share of variation in total area across the 756 definitions (sum of squares)", y = NULL,
    subtitle = "Labels: shares of at least 5%."
  ) +
  theme_minimal(base_size = 10) +
  theme(
    panel.grid.minor = element_blank(),
    panel.grid.major.y = element_blank(),
    axis.text = element_text(colour = "#666666"),
    strip.text = element_text(face = "bold", hjust = 0),
    legend.position = "top"
  )
ggsave(file.path(summary_dir, "figures", "variance_split.png"), plot, width = 10, height = 5, dpi = 200,
       bg = "white")
message("Wrote ", file.path(summary_dir, "variance_split.csv"), " and figures/variance_split.png")
