"""Test the power_stability app."""

import pytest
from playwright.sync_api import Page, expect
from shiny.playwright import controller as ctrl
from shiny.run import ShinyAppProc


@pytest.mark.manual
def test_app(page: Page, local_app: ShinyAppProc) -> None:
    """Test if app starts & works as expected.

    FYI:
            ! test runs on local file !
            ! Runs on manual tests only, since it requires OMERO connection !
    """
    # Navigate to the app URL when it's ready
    page.goto(local_app.url)

    # Check Sidebar     ------------------------------------------------------
    # Check sites
    sites = ctrl.InputSelect(page, "site")
    sites.expect_label("Select the site")
    sites.expect_choices(["TestSite"], timeout=10000)

    # Check microscope choices
    mics = ctrl.InputSelect(page, "microscope")
    mics.expect_label("Select a microscope")
    mics.expect_choices(["TestMic"])

    # Check objective choices
    objs = ctrl.InputSelect(page, "objective")
    objs.expect_choices(["TestObj"])

    # Check info choices
    info = ctrl.InputSelect(page, "info")
    info.expect_choices(["TestInfo"])

    # Check Average power stability card        ------------------------------
    intervals = ctrl.InputSelect(page, "input_interval_selection")
    intervals.expect_label("Select a measurement interval")
    intervals.expect_choices(["2.0s", "30.0s"])
    intervals.expect_selected("2.0s")

    # There are no files for 2s, so no data plot expected
    average_card = ctrl.NavsetCardUnderline(page, "avg_stability_card")
    average_plot = ctrl.OutputUi(page, "show_plot")
    expect(average_plot.loc).to_contain_text(
        expected="No data to visualise!", timeout=5000
    )
    average_card.set("Table")
    average_table = ctrl.OutputDataFrame(page, "show_table_all_waves")
    average_table.expect_nrow(0)
    average_table.expect_ncol(0)

    # Check the buttons
    avg_real_button = ctrl.DownloadButton(page, "download_all_csvs")
    avg_fake_button = ctrl.InputActionButton(page, "download_placeholder_1")
    # assert avg_fake_button.loc.is_visible() # works
    # avg_fake_button.expect_label("Download CSVs (.zip)") # works
    expect(avg_fake_button.loc).to_be_visible()
    expect(avg_real_button.loc).not_to_be_visible()
    avg_fake_button.expect_disabled(True)

    # Switch to 30s, where there are measurements       ########
    average_card.set("Plot")
    intervals.set("30.0s")
    expect(average_plot.loc).not_to_contain_text(
        expected="No data to visualise!", timeout=5000
    )
    average_card.set("Table")
    average_table.expect_ncol(4)
    average_table.expect_nrow(714)
    # Check the buttons again
    expect(avg_fake_button.loc).not_to_be_visible()
    expect(avg_real_button.loc).to_be_visible()
    expect(avg_real_button.loc).not_to_be_disabled()

    # Check per wavelength card         --------------------------------------
    # Go back to no data
    average_card.set("Plot")
    intervals.set("2.0s")

    # Check the selection and plot
    wave_select = ctrl.InputSelect(page, "input_select_wave")
    wave_select.expect_label("Select a wavelength")
    wave_select.expect_choices([])

    plot_per_wavelength = ctrl.OutputUi(page, "render_single_wavelength_plot")
    expect(plot_per_wavelength.loc).to_contain_text("No data to visualise!")

    per_wave_card = ctrl.NavsetCardUnderline(page, "stability_wave_card")
    per_wave_card.set("Table")
    per_wave_real_button = ctrl.DownloadButton(
        page, "download_single_wave_csvs"
    )
    per_wave_fake_button = ctrl.InputActionButton(
        page, "download_placeholder_2"
    )

    table_info = ctrl.OutputUi(page, "show_selected_wavelength")
    expect(table_info.loc).to_contain_text("Selected wavelength: n/a")

    per_wave_table = ctrl.OutputDataFrame(page, "show_table_single_wave")
    per_wave_table.expect_nrow(0)
    per_wave_table.expect_ncol(0)

    expect(per_wave_real_button.loc).not_to_be_visible()
    expect(per_wave_fake_button.loc).to_be_visible()
    expect(per_wave_fake_button.loc).to_be_disabled()

    # Switch to data        #####################
    intervals.set("30.0s")
    per_wave_card.set("Plot")
    wave_select.expect_choices(["355", "470", "560"])
    wave_select.expect_selected("355")

    per_wave_card.set("Table")
    expect(table_info.loc).to_contain_text("Selected wavelength: 355nm")
    per_wave_table.expect_ncol(2)
    per_wave_table.expect_nrow(240)

    expect(per_wave_real_button.loc).to_be_visible()
    expect(per_wave_fake_button.loc).not_to_be_visible()
    expect(per_wave_real_button.loc).not_to_be_disabled()

    print("Done")
