# Export patch-stage objects held only in the targets store, so the Python
# port (analysis/compare_patches.py) can be checked against them:
#   vegetation_patch_labels.csv  class-group shares per patch (R patch ids,
#                                as in patch_ids_vegetation.tif)
#   label_groups.yml             the class codes of each label group
# Written to <derived_dir>/<run>/reference/. Labels are skipped if the store
# has none (e.g. the England store, whose run stopped before them).
#
# Run from the project root, with the store of the run to export:
#   Rscript analysis/export_patch_reference.R
#   TAR_PROJECT=england Rscript analysis/export_patch_reference.R

library(targets)

run_config <- tar_read(run_config)
out_dir <- file.path(run_config$derived_dir, run_config$run_name, "reference")
dir.create(out_dir, recursive = TRUE, showWarnings = FALSE)

yaml::write_yaml(tar_read(label_groups), file.path(out_dir, "label_groups.yml"))

built <- tar_meta(fields = c(name, error)) |>
  dplyr::filter(name == "vegetation_patch_labels", is.na(error))
if (nrow(built) == 1) {
  tar_read(vegetation_patch_labels) |>
    readr::write_csv(file.path(out_dir, "vegetation_patch_labels.csv"))
}

message("Wrote ", toString(list.files(out_dir)), " to ", out_dir)
