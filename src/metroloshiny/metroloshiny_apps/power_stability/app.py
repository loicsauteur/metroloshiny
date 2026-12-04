import io
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from shiny import reactive
from shiny import ui as core_ui
from shiny.express import input, render, ui
from shinywidgets import render_plotly

from metroloshiny.utils.common_utils import (
    get_nice_objective_name,
    get_version,
    set_local_file,
)
from metroloshiny.utils.dataframe_utils import filter_by_column_value
from metroloshiny.utils.plot_utils import nm_to_rgb, no_data_plotly
from metroloshiny.utils.read_file import get_data_folder, get_sheet, load_doc
from metroloshiny.utils.yaml_utils import read_long_term_power_yaml

# TODO - REMEMBER: i need the same local files as on the server when working with the google sheet...


# Load Data
use_dev_local_file = set_local_file()
sheet_doc = load_doc(dev_local_file=use_dev_local_file)
wsheet_psf, dataframe = get_sheet(
    sheet_doc, "Long term power", dev_local_file=use_dev_local_file
)
# Load objectives dataframe conditionally
objective_df = None
if dataframe["Objective"].str.startswith("ID").any():
    _, objective_df = get_sheet(
        sheet_doc, "Objectives", dev_local_file=use_dev_local_file
    )

# Global variable       ------------------------------------------------------
power_data_dir = get_data_folder() / "long_term_power_data"
sites = np.unique(np.asarray(dataframe["Site"]))

# Reactive variables              --------------------------------------------
# Remember choices for objectives (to maybe create an objective_db table)
objective_choices = reactive.value(None)


# Create UI         ----------------------------------------------------------
ui.page_opts(
    title="Metrology: Long and short term power stability",
    footer=f"Version {get_version()}",
)

with ui.nav_panel(title=""):
    # Sidebar          -------------------------------------------------------
    with ui.layout_sidebar():
        with ui.sidebar():
            ui.input_select("site", "Select the site", choices=list(sites))
            ui.input_select("microscope", "Select a microscope", choices=[])
            ui.input_select("objective", "Select an objective", choices=[])
            ui.input_select("info", "Filter by info column", choices=[])

        # Average stability for all wavelengths         ######################
        with ui.navset_card_underline(
            title="Average power stability", id="avg_stability_card"
        ):
            with ui.nav_panel(title="Plot"):

                @render.ui
                def show_interval_selection():
                    """Show the interval drop-down selection."""
                    return input_interval_selection

                @render_plotly
                def show_plot():
                    """Render the plotly plot."""
                    df = load_files()
                    return create_average_plot(df)

            with ui.nav_panel(title="Table"):

                @render.data_frame
                def show_table_all_waves():
                    """Show the dataframe with all wavelengths."""
                    df = load_files()
                    return render.DataGrid(df, filters=True)

                # Include a download button
                with ui.hold():
                    # Hold allows to prevent display of UI elements

                    @render.download_button(
                        filename=lambda: (
                            f"{date.today().isoformat()}_power_stability.zip"
                        ),
                        media_type="application/zip",
                    )
                    def download_all_csvs():
                        """Create and download a zip file with all measurements."""
                        # Read all yaml files as dataframes
                        files = yaml_files_to_dfs(get_file_path_list())

                        # Create zip file
                        buf = io.BytesIO()
                        with zipfile.ZipFile(
                            buf, "w", zipfile.ZIP_DEFLATED
                        ) as zf:
                            for name, df in files.items():
                                zf.writestr(name, df.to_csv(index=False))

                        # Yield the zipfile
                        yield buf.getvalue()

                @render.ui
                def render_multi_wavelength_download_btn():
                    """Render an active download button conditionally.

                    Only enables the download button if there is a non-empty table.
                    """
                    if load_files().empty:
                        # Placeholder (normal) button, which is disabled
                        return core_ui.input_action_button(
                            "download_placeholder_1",
                            "Download CSVs (.zip)",
                            disabled=True,
                        )
                    else:
                        # Download button, which links to the download_all_csvs function above
                        return core_ui.download_button(
                            "download_all_csvs", "Download CSVs (.zip)"
                        )

        # Stability per wavelength                  ##########################
        with ui.navset_card_underline(
            title="Power stability per wavelength", id="stability_wave_card"
        ):
            with ui.nav_panel("Plot"):

                @render.ui
                def render_wavelength_selection():
                    """Render the UI wavelength drop-down selection."""
                    return input_select_wave

                @render_plotly
                def render_single_wavelength_plot():
                    """Render the plot for a single wavelength selection."""
                    return create_single_plot()

            with ui.nav_panel("Table"):

                @render.text
                def show_selected_wavelength():
                    """Inform about the selected wavelength."""
                    wave = input.input_select_wave()
                    wave = "n/a" if wave is None else f"{wave}nm"
                    return f"Selected wavelength: {wave}"

                @render.data_frame
                def show_table_single_wave():
                    """Show the table for a single wavelength."""
                    return create_table_from_single_plot()

                # Include a download button
                with ui.hold():
                    # Hold allows to prevent display of UI elements

                    @render.download_button(
                        # label="Download all CSVs (.zip)",
                        filename=lambda: (
                            f"{date.today().isoformat()}_power_stability.zip"
                        ),
                        media_type="application/zip",
                    )
                    def download_single_wave_csvs():
                        """Create and download a zip file with all measurements."""
                        # Read all yaml files as dataframes
                        files = yaml_files_to_dfs(get_file_path_list())
                        # Filter the dict{file_name:df} for files for the selected wavelengths
                        wave = input.input_select_wave()
                        filtered_files = {
                            k: v
                            for k, v in files.items()
                            if f"__w{wave}__" in k
                        }

                        # Create zip file
                        buf = io.BytesIO()
                        with zipfile.ZipFile(
                            buf, "w", zipfile.ZIP_DEFLATED
                        ) as zf:
                            for name, df in filtered_files.items():
                                zf.writestr(name, df.to_csv(index=False))

                        # Yield the zipfile
                        yield buf.getvalue()

                @render.ui
                def render_single_wavelength_download_btn():
                    """Render an active download button conditionally.

                    Only enables the download button if there is a non-empty table.
                    """
                    if create_table_from_single_plot().empty:
                        # Placeholder (normal) button, which is disabled
                        return core_ui.input_action_button(
                            "download_placeholder_2",
                            "Download CSVs (.zip)",
                            disabled=True,
                        )
                    else:
                        # Download button, which links to the render.download_button above
                        return core_ui.download_button(
                            "download_single_wave_csvs", "Download CSVs (.zip)"
                        )


# Functions (general)                        ---------------------------------


def yaml_files_to_dfs(paths: list[str]) -> dict[str, pd.DataFrame]:
    """Read YAML files to dataframes for download.

    Parameters
    ----------
    paths : list[str]
        List of yaml file pats to read from

    Returns
    -------
    dict
        - key = file name (with .csv extension)
        - value = dataframe
    """
    out_dict = {}
    for path in paths:
        file_name = Path(path).name.replace(".yaml", ".csv")
        try:
            out_dict[file_name] = read_long_term_power_yaml(path)
        except Exception:
            # In case the file is missing, skip it
            # Missing files are not shown in the table, i.e.
            # download button will be disabled if no data is available.
            pass
    return out_dict


# Plot creation function            ------------------------------------------


@reactive.calc
def create_single_plot():
    """Create a plot for a single wavelength and multiple dates.

    Reactive calculation that works on a dataframe with columns:
    - Time (s) or Time (min)
    - Wavelength
    - multiple dates (YYYYMMDD)

    Requires also an input wavelength (int) for the selected wavelength.

    Returns
    -------
    plotly.express.line
        The plot
    """
    # Get the filtered plot for the selected wavelength
    df = create_table_from_single_plot()

    # Return empty plot if there is no data
    if df.empty:
        return no_data_plotly()

    # Column title for the x-axis
    x_col = df.columns[0]  # Time column (maybe (s) or (ming))

    # Identify the max power for adjusting the plot y-range (across all wavelengths)
    y_max = load_files().iloc[:, 2:].max().max()

    # Melt date dataframe, to have columns: Time, Date, Power
    cur_df = df.melt(
        id_vars=[x_col],
        value_vars=df[1:],
        var_name="Date",
        value_name="Power (mW)",
    )

    # Create plot
    plot = px.line(
        data_frame=cur_df,
        x=x_col,
        y="Power (mW)",  # Grouping (i.e. Legend entries)
        color="Date",
        symbol=None,
        line_dash=None,  # for px.line
        markers=False,  # for px.line
        # Fix the Y-axis range
        range_y=[0, y_max * 1.05],  # +5%
        hover_name="Date",
        hover_data={
            "Date": False,  # Removed because in 'header'
            "Power (mW)": ":.3f",
            x_col: True,
        },
    )
    plot.update_layout(
        xaxis_title=x_col,
        template="plotly_white",
    )
    return plot


def create_average_plot(df: pd.DataFrame):
    """Create a plot for all available wavelengths and dates.

    Per wavelength:
    - shows a band from min - max value (in wavelength color with low alpha)
    - shows the average among the dates (in wavelength color, no alpha)
    - individual date lines are not shown at start, but selectable via legend (random colors)

    Parameters
    ----------
    df : pd.DataFrame
        with columns:
        - Time (s)
        - Wavelength
        - multiple dates (YYYYMMDD)

    Returns
    -------
    plotly.express.line
    """
    # Show no data plot if dataframe is empty
    if df.empty:
        return no_data_plotly()

    # Column title for the x-axis
    x_col = df.columns[0]  # Time column (maybe (s) or (min))

    # Get the wavelengths (make sure it is ints)
    waves = np.unique(np.asarray(df["Wavelength"]))
    waves = [int(w) for w in waves]

    # FIXME adding random rows for testing  -------------------------------
    # _df = df.copy()
    # cols = _df.columns[-2:]
    # _df["20270101"] = _df[cols[0]].combine_first(_df[cols[1]])
    # _df = _df.drop(columns=cols)
    # df["20270101"] = _df["20270101"] * np.random.uniform(0.9, 1.1, len(df))
    # df["20270102"] = _df["20270101"] * np.random.uniform(0.9, 1.1, len(df))
    # print(df)
    # ---------------------------------------------------------------------

    # Create the plot (per wavelength)
    fig = go.Figure()
    for wave in waves:
        cur_df = filter_by_column_value(df, "Wavelength", wave)
        # Drop columns, which do not have any values
        cur_df = cur_df.dropna(axis=1, how="all")
        # FIXME not sure if necessary, but drop nan rows
        cur_df = cur_df.dropna(axis=0, how="any")

        date_cols = list(cur_df.columns[1:])
        # Rename date columns to include the wavelength
        new_cols = {c: f"{c} {wave}nm" for c in date_cols}
        cur_df.rename(columns=new_cols, inplace=True)
        date_cols = list(cur_df.columns[1:])

        x = cur_df[x_col]
        vals = cur_df[date_cols]

        # Calculate mean, min & max across the different dates
        y_mean = vals.mean(axis=1)
        y_min = vals.min(axis=1)
        y_max = vals.max(axis=1)

        # Create an RGB color (without the alpha at the moment)
        r, g, b = nm_to_rgb(wave)
        color_str = f"rgba({r}, {g}, {b}, "

        # Min/max band (upper bound first, then lower bound filled up to it)
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y_max,
                mode="lines",
                line={"width": 0},
                name="Max",
                legendgroup="band",
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y_min,
                mode="lines",
                line={"width": 0},
                fill="tonexty",
                fillcolor=color_str + "0.2)",
                name="Min/Max band",
                legendgroup="band",
                hoverinfo="skip",
                showlegend=False,
            )
        )
        # Add average as a line (in color with the wave length)
        fig.add_trace(
            go.Scatter(
                x=x,
                y=y_mean,
                mode="lines",
                line={
                    "color": color_str + "1.0)",
                    "width": 3,
                },
                hovertemplate=(
                    "<b>%{fullData.name}</b><br>"
                    "Power: %{y:.3f} mW<br>"
                    "Time: %{x} min<br><extra></extra>"
                    if "min" in x_col
                    else "Time: %{x} s<br><extra></extra>"
                ),
                name=f"Average {wave}nm",
                showlegend=False,
            )
        )
        # Add individual columns (with a legend entry)
        for col in date_cols:
            fig.add_trace(
                go.Scatter(
                    x=x,
                    y=cur_df[col],
                    mode="lines",
                    line={"width": 1.5},
                    name=str(col),
                    hovertemplate=(
                        "<b>%{fullData.name}</b><br>"
                        "Power: %{y:.3f} mW<br>"
                        "Time: %{x} min<br><extra></extra>"
                        if "min" in x_col
                        else "Time: %{x} s<br><extra></extra>"
                    ),
                    connectgaps=False,  # leaves the gap where column 2 is NaN # FIXME that is from Claude
                    visible="legendonly",  # Hides the line at plot creation, but can be activated from legend
                )
            )

    fig.update_layout(
        xaxis_title=x_col,
        yaxis_title="Power (mW)",
        hovermode="x",  # Show info for all lines on x as individual colored boxes
        # "x unified", # Shows info for all lines in a single box
        # "closest" shows only for single measurement point
        template="plotly_white",
    )
    return fig


# Reactive calculations             ------------------------------------------


@reactive.calc
def create_table_from_single_plot() -> pd.DataFrame:
    """Filter a dataframe for chosen wavelength, to plot for multiple dates.

    Reactive calculation that works on a dataframe with columns:
        - Time (s)
        - Wavelength
        - multiple dates (YYYYMMDD)

    Requires also an input wavelength (int) for the selected wavelength.

    Returns
    -------
    pd.DataFrame
        with columns:
        - Time (s) or Time (min)
        - multiple dates (YYYYMMDD)
    """
    # Get the relevant data
    df = load_files()
    wave = input.input_select_wave()
    # Return empty plot if there is no data
    if df.empty or wave is None:
        return pd.DataFrame()

    # Convert the wavelength to integer
    wave = int(wave)

    # Filter the dataframe for the selected wavelength
    cur_df = filter_by_column_value(df, "Wavelength", wave)
    # Drop columns, which do not have any values
    cur_df = cur_df.dropna(axis=1, how="all")
    # FIXME not sure if necessary, but drop nan rows
    cur_df = cur_df.dropna(axis=0, how="any")

    return cur_df


@reactive.calc
def load_files() -> pd.DataFrame:
    """Load the yaml files for visualization.

    Returns
    -------
    pd.DataFrame
        with columns:
        - Time (s) or Time (min) if longer than 1000s
        - Wavelength
        - multiple dates (YYYYMMDD)
    """
    # Get a list of file paths
    file_list = get_file_path_list()
    if len(file_list) == 0:
        return pd.DataFrame()

    # Read files to dataframes (and remember those which are missing)   ######
    dfs = []
    missing_files = []
    for f in file_list:
        # Identify the wavelength
        wave = int(f.split("__w")[1].split("__")[0])
        date = f.split("__d")[1].split(".yaml")[0]
        try:
            df = read_long_term_power_yaml(f)
            # Add a column to identify the wavelength
            df.insert(1, "Wavelength", [wave] * len(df))
            # Rename the Power (mW) to the current date
            df = df.rename(columns={"Power (mW)": date})

            # # Melt the dataframe
            # df = df.melt(id_vars=["Wavelength", "Time (s)"], var_name="Date", value_name="Value")
            # # Re-order columns. Gives columns [Wavelength, Time (s), Date, Value]
            # df = df[["Time (s)", "Date", "Wavelength", "Value"]]
            dfs.append(df)
        except FileNotFoundError:
            missing_files.append(f.split("/")[-1])

    # Inform about missing files        #########
    if len(dfs) == 0 and len(missing_files) > 0:
        ui.notification_show(
            "None of the measurement files were found!",
            id="missing_files",
            type="error",
        )
        return pd.DataFrame()
    elif len(missing_files) > 0:
        ui.notification_show(
            f"Some measurement files were not found: {[Path(f).name for f in missing_files]}",
            id="missing_files",
            type="warning",
        )

    # Merge all dataframes into one         ##################################
    df = pd.concat(dfs, ignore_index=True)
    # Make sure that there is only one time & wavelength row (i.e. un-stagger the df)
    df = (
        df.groupby(["Time (s)", "Wavelength"], as_index=False)
        .first()
        .sort_values(["Wavelength", "Time (s)"])
    )

    # Convert time to minutes if max > 1000s
    x_col = "Time (s)"
    if df[x_col].max() > 1000:
        df[x_col] = df[x_col].div(60).round(1)
        df.rename(columns={x_col: "Time (min)"}, inplace=True)

    return df


@reactive.calc
def get_file_path_list() -> list[str]:
    """Get a list of file paths to be loaded.

    Returns
    -------
    list[str]
        list of absolute yaml file paths (may be empty)
    """
    # Get a list of files
    df_files = get_file_dataframe()

    # Return empty dataframe if no files
    if df_files.empty:
        return []

    # Create a file path list
    return [
        str(power_data_dir / v)
        for v in df_files.iloc[:, 1:].values.ravel()
        if v != ""
    ]


@reactive.calc
def get_file_dataframe() -> pd.DataFrame:
    """Filter the sheet dataframe for the UI selections.

    Return
    ------
    pd.DataFrame
        May be empty and with columns:
        - Wavelength
        - Dates (multiple in format YYYYMMDD)
    """
    # Filter the google spreadsheet by the selections
    _site = input.site()
    _mic = input.microscope()
    _obj = input.objective()
    _info = input.info()
    _interval = input.input_interval_selection()

    df = filter_by_column_value(dataframe.copy(), "Site", _site)
    df = filter_by_column_value(df, "Microscope", _mic)
    df = filter_by_column_value(df, "Objective", _obj)
    df = filter_by_column_value(df, "Info", _info)
    df = filter_by_column_value(df, "Interval", _interval)

    # Remove columns with only NaN values
    df = df.dropna(axis=1, how="all", ignore_index=True)
    # Convert remaining NaNs to empty strings (helps for local file)
    df.fillna("", inplace=True)
    # Remove columns with only empty strings (does not handle spaces...)
    df = df.loc[:, (df != "").any(axis=0)]

    return df


# Reactive functions - Sidebar      ------------------------------------------


@reactive.effect
@reactive.event(input.site)
def update_microscope_choices():
    """Update microscope choices based on site selection."""
    # Filter the data frame (always the original) and
    # set the reactive result dataframe
    df_filtered = filter_by_column_value(
        dataframe.copy(), "Site", input.site()
    )
    # Get a list of microscopes and set the reactive result
    m_filtered = np.unique(np.asarray(df_filtered["Microscope"]))
    # Update the ui selection (using the reactive variable)
    ui.update_select("microscope", choices=list(m_filtered))


@reactive.effect
@reactive.event(input.microscope, input.site)
def update_objective_choices():
    """Update objective choices based on microscope selection."""
    # Filter original df from start
    df_filtered = filter_by_column_value(
        dataframe.copy(), "Site", input.site()
    )
    df_filtered = filter_by_column_value(
        df_filtered, "Microscope", input.microscope()
    )
    # Get a list of unique objective choices
    o = np.unique(np.asarray(df_filtered["Objective"]))
    # Create a dictionary with adapted names for IDs
    o_dict = {i: get_nice_objective_name(objective_df, i) for i in o}

    # Update the ui selection
    ui.update_select("objective", choices=o_dict)
    # Update the objective choices
    objective_choices.set(o_dict.keys())


@reactive.effect
@reactive.event(input.objective, input.microscope, input.site)
def update_info_choices():
    """Update info choices based on microscope & objective selection."""
    # Filter original df from start
    df_filtered = filter_by_column_value(
        dataframe.copy(), "Site", input.site()
    )
    df_filtered = filter_by_column_value(
        df_filtered, "Microscope", input.microscope()
    )
    df_filtered = filter_by_column_value(
        df_filtered, "Objective", input.objective()
    )
    # Get a list of unique info items
    i = np.unique(np.asarray(df_filtered["Info"]))
    # Update the ui selection
    ui.update_select("info", choices=list(i))


# Reactive functions - other        ------------------------------------------


@reactive.effect
@reactive.event(input.info)
def update_interval_choices():
    """Update interval choices based on sidebar selections."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    df = filter_by_column_value(df, "Info", input.info())
    # Get a list of unique intervals
    i = np.unique(np.asarray(df["Interval"]))
    # Update the ui selection
    ui.update_select("input_interval_selection", choices=list(i))


@reactive.effect
@reactive.event(load_files)
def update_available_wavelengths():
    """Update the UI selection for wavelength."""
    df = load_files()
    if df.empty:
        ui.update_select("input_select_wave", choices=[])
    else:
        # Get a list of available wavelength
        waves = np.unique(np.asarray(df["Wavelength"]).astype(int)).tolist()
        ui.update_select("input_select_wave", choices=waves, selected=waves[0])


# UI elements                   ----------------------------------------------


input_interval_selection = ui.input_select(
    "input_interval_selection", "Select a measurement interval", choices=[]
)

input_select_wave = ui.input_select(
    "input_select_wave", "Select a wavelength", choices=[]
)
