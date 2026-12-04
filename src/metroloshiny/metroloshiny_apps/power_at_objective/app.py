import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.express as px
import seaborn as sns
from shiny import reactive
from shiny.express import input, render, ui
from shinywidgets import render_plotly

from metroloshiny.utils.common_utils import (
    create_css_color_dict,
    get_nice_objective_name,
    get_version,
    set_local_file,
)
from metroloshiny.utils.dataframe_utils import (
    filter_by_column_value,
    get_power_over_time_data,
    keep_non_nan_rows,
)
from metroloshiny.utils.read_file import (
    get_sheet,
    load_doc,
)

# Load Data
use_dev_local_file = set_local_file()
sheet_doc = load_doc(dev_local_file=use_dev_local_file)
wsheet_psf, dataframe = get_sheet(
    sheet_doc, "Power", dev_local_file=use_dev_local_file
)
# Load objectives dataframe conditionally
objective_df = None
if dataframe["Objective"].str.startswith("ID").any():
    _, objective_df = get_sheet(
        sheet_doc, "Objectives", dev_local_file=use_dev_local_file
    )

# FIXME: on line 466 - not sure how: UserWarning: Ignoring `palette` because no `hue` variable has been assigned.

# FIXME: CSU-W1 laser (50um disk) data has lots of 1 values in the table... maybe something went wrong during copy?? TODO check original data

# Global variable       ------------------------------------------------------

# Reactive & general variables      ------------------------------------------
sites = np.unique(np.asarray(dataframe["Site"]))
light_kinds = list(dataframe.columns[4:6])  # Laser or LED
# Contains filtered dataframe by sidebar selection except line & power
df_data = reactive.value(None)


# Create UI         ----------------------------------------------------------
ui.page_opts(title="Metrology: Power", footer=f"Version {get_version()}")
with ui.nav_panel(title="Light Source Power"):
    # Sidebar          -------------------------------------------------------
    with ui.layout_sidebar():
        with ui.sidebar():
            ui.input_select("site", "Select the site", choices=list(sites))
            ui.input_select("microscope", "Select a microscope", choices=[])
            ui.input_select("objective", "Select an objective", choices=[])
            ui.input_select("info", "Filter by info column", choices=[])
            ui.input_select("kind", "Select light source kind", choices=[])
            ui.input_select("line", "Select a wavelength [nm]", choices=[])
            ui.input_select(
                "power", "Select power [%]", choices=[], multiple=True
            )

        # Plot linearity        ----------------------------------------------
        with ui.navset_card_underline(
            title="Power linearity", id="linearity_card"
        ):
            with ui.nav_panel(title="Plot"):

                @render.ui
                def show_single_date_selection():
                    """Show selection UI for picking a date."""
                    choices = get_measurement_dates()
                    sds = ui.input_select(
                        "single_date_selection",
                        "Select a date",
                        choices=choices,
                        selected=None if len(choices) == 0 else choices[-1],
                    )
                    return sds

                @render.plot
                def plot_power_linearity():
                    """Render the power linearity plot."""
                    df = create_power_linearity_table()
                    return create_power_linearity_plot(df)

            with ui.nav_panel(title="Table"):

                @render.data_frame
                def show_power_linearity():
                    """Show the filtered data table."""
                    df = create_power_linearity_table()
                    return render.DataGrid(df, filters=True)

        # Plot stability        ----------------------------------------------
        with ui.navset_card_underline(
            title="Power stability", id="stability_card"
        ):
            with ui.nav_panel(title="Plot"):

                @render_plotly
                def plot_power_stability():
                    """Render the power stability plot."""
                    df = create_power_stability_table()
                    # Plot creation takes care of all checks
                    return create_power_stability_plot(df)

            with ui.nav_panel(title="Table"):

                @render.data_frame
                def show_power_stability():
                    """Show the filtered data table."""
                    df = create_power_stability_table()
                    return render.DataGrid(df, filters=True)


# Reactive functions        --------------------------------------------------


@reactive.calc
def create_power_stability_table() -> pd.DataFrame:
    """Create a dataframe for power stability.

    Sorts the date columns.
    Does not pivot the table.

    Returns
    -------
    pd.DataFrame
    """
    df = df_data.get()
    # Return empty df, if data not ready
    if df is None or df.empty:
        return pd.DataFrame()

    # Sort the dates
    df = pd.DataFrame(df.copy())
    sorted_headers = list(df.columns[:2])
    for d in sorted(df.columns[2:]):
        sorted_headers.append(d)
    df = df.reindex(sorted_headers, axis=1)
    return df


@reactive.calc
@reactive.event(df_data, input.single_date_selection)
def create_power_linearity_table() -> pd.DataFrame:
    """Create a power linearity table.

    Removes not-selected date columns.

    Returns
    -------
    pd.DataFrame
    """
    df = df_data.get()
    date = input.single_date_selection()
    # Return empty DataFrame if None (or empty)
    if df is None or date is None:
        return pd.DataFrame()
    if df.empty:
        return df
    df = pd.DataFrame(df.copy())  # ensure type for coding & work with copy
    # Fix when swapping microscope, when df probably not ready yet
    if date not in list(df.columns):
        return pd.DataFrame()
    # Fix when swapping info column, "kind" may not be updated yet
    if input.kind() not in list(df.columns):
        return pd.DataFrame()
    # Filter df by the selected line
    if input.line() != "All":
        df = filter_by_column_value(
            df, input.kind(), float(input.line()), drop_column=False
        )

    # Remove measurement columns, except the need one...
    df = df[[input.kind(), "Power [%]", date]]
    return df


@reactive.calc
@reactive.event(df_data)
def get_measurement_dates() -> list[str]:
    """Get a list of dates where measurements were done.

    Keeps all power rows in the DataFrame, but filters by wavelength.

    Returns
    -------
    list[str]
        Dates to select in format as table (YYYYmmdd)
    """
    df = df_data.get()
    if df is None or input.kind() not in df.columns:
        return []
    if input.line() != "All":
        df = filter_by_column_value(
            df, input.kind(), float(input.line()), drop_column=False
        )
    return list(df.columns[2:])


@reactive.effect
@reactive.event(
    input.power,
    input.line,
    input.kind,
    input.info,
    input.objective,
    input.microscope,
    input.site,
)
def create_filtered_dataframe():
    """Filter the data by sidebar selections, except wavelength and power."""
    # Check that all selections are valid (not None)
    site_ = input.site()
    mic_ = input.microscope()
    obj_ = input.objective()
    info_ = input.info()
    if None in [site_, mic_, obj_, info_]:
        df_data.set(None)
        return
    # Filter the dataframe and set the reactive value (work with df copy)
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    df = filter_by_column_value(df, "Info", input.info())
    # Drop the light source kind which is not selected
    for k in light_kinds:
        if input.kind() != k:
            df = df.drop(columns=[k])
    # Sanity checks
    if input.line() is None:
        df_data.set(None)
        return
    # Filter on selected power
    if input.power() is None:
        df_data.set(None)
        return
    # (Do not filter the df by wavelength or power yet)
    # Drop all nan columns
    df = df.dropna(axis=1, how="all")
    df_data.set(df)


@reactive.effect
@reactive.event(input.site)
def update_microscope_choices():
    """Update microscope choices based on site selection."""
    # Filter the data frame (always the original) and
    # set the reactive result dataframe
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    # Get a list of microscopes and set the reactive result
    m_filtered = np.unique(np.asarray(df["Microscope"]))
    # Update the ui selection (using the reactive variable)
    ui.update_select("microscope", choices=list(m_filtered))


@reactive.effect
@reactive.event(input.microscope, input.site)
def update_objective_choices():
    """Update objective choices based on microscope selection."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    # Get a list of unique objective choices
    o = np.unique(np.asarray(df["Objective"]))
    # Create a dictionary with adapted names for IDs
    o_dict = {i: get_nice_objective_name(objective_df, i) for i in o}
    # Update the ui selection
    ui.update_select("objective", choices=o_dict)


@reactive.effect
@reactive.event(input.objective, input.microscope, input.site)
def update_info_choices():
    """Update info choices based on microscope & objective selection."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    # Get a list of unique info items
    i = np.unique(np.asarray(df["Info"]))
    # Update the ui selection
    ui.update_select("info", choices=list(i))


@reactive.effect
@reactive.event(input.info, input.objective, input.microscope, input.site)
def update_kind_selection():
    """Update light source kind choices available."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    df = filter_by_column_value(df, "Info", input.info())
    # Select the light source kind that has values
    kinds = []
    for k in light_kinds:
        if len(df.dropna(subset=[k])) > 0:
            kinds.append(k)
    ui.update_select("kind", choices=kinds)


@reactive.effect
@reactive.event(
    input.kind, input.info, input.objective, input.microscope, input.site
)
def update_wavelength_choices():
    """Update available wavelength selections."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    df = filter_by_column_value(df, "Info", input.info())
    if input.kind() is None:
        return
    df = keep_non_nan_rows(df, column_name=input.kind())
    # Get a list of unique wavelengths
    w = np.unique(np.asarray(df[input.kind()]))
    if len(w) == 0:
        ui.update_select("line", choices=[])
        return
    # Append entry for "All"
    w = [str(i) for i in w]
    w.append("All")
    ui.update_select("line", choices=w)


@reactive.effect
@reactive.event(
    input.line,
    input.kind,
    input.info,
    input.objective,
    input.microscope,
    input.site,
)
def update_power_choices():
    """Update available wavelength selections."""
    # Filter original df from start
    df = filter_by_column_value(dataframe.copy(), "Site", input.site())
    df = filter_by_column_value(df, "Microscope", input.microscope())
    df = filter_by_column_value(df, "Objective", input.objective())
    df = filter_by_column_value(df, "Info", input.info())
    if input.kind() is None:
        return
    df = keep_non_nan_rows(df, column_name=input.kind())
    if input.line() is None:
        return
    if input.line() != "All":
        df = filter_by_column_value(df, input.kind(), float(input.line()))
    # Get a list of unique wavelengths
    p = np.unique(np.asarray(df["Power [%]"]))
    if len(p) == 0:
        ui.update_select("power", choices=[])
        return
    # Update all choices and select the first one
    p = [str(i) for i in p]
    ui.update_select("power", choices=p, selected=p[0])


# General functions         --------------------------------------------------


def create_power_linearity_plot(df: pd.DataFrame):  # -> sns.lineplot:
    """Create the power linearity line plot.

    Parameters
    ----------
    df : pd.DataFrame
        With 3 columns: [Line, Power, Date]

    Returns
    -------
    sns.lineplot
    """
    fig, ax = plt.subplots()
    if df.empty:
        # Show empty plot
        ax.text(0.5, 0.5, "No data to visualise!", ha="center", va="center")
        ax.set_axis_off()
        return fig

    # Work with a copy of the dataframe
    df = df.copy()
    # Merge the first two columns
    df["Line [nm] @ [%]"] = (
        df[df.columns[0]].astype(int).astype(str)
        + " @ "
        + df[df.columns[1]].astype(int).astype(str)
    )
    # Reorder columns (new col to the beginning, keep all cols)
    cols = list(df)
    cols.insert(0, cols.pop(cols.index(cols[-1])))
    df = df.loc[:, cols]
    # Pivot the table
    df = df.melt(
        id_vars=df.columns[:3],
        var_name="Date",
        value_name="mW",
    )

    # Create the plot
    plot = sns.lineplot(
        data=df,
        markers=True,
        style=df.columns[1],  # ensure markers
        dashes=False,  # keep solid lines
        x=df.columns[2],  # Power
        y=df.columns[4],  # Date
        hue=df.columns[1],  # Line
        palette="turbo",
        hue_norm=(380, 700),
        legend="full",  # ensure precise wavelength value
    )
    # Move the legend to the right of the plot
    legend = ax.get_legend()
    legend.set_bbox_to_anchor((1.05, 1))
    legend.set_loc("upper left")
    legend.set_frame_on(False)
    fig.tight_layout()
    return plot


def create_power_stability_plot(df: pd.DataFrame):  # -> sns.lineplot:
    """Create the power stability line plot.

    Parameters
    ----------
    df : pd.DataFrame
        With columns: [Line, Power] and multiple Date columns

    Returns
    -------
    sns.lineplot
    """
    # Show not plot if there is no or not enough data
    if df.empty or len(df.columns) < 3:
        return no_data_fig()
    line = input.line()
    prct = input.power()
    # Make sure that a power is selected
    if prct is None or len(prct) == 0:
        return no_data_fig("Please select Power % values")
    # Do not show a plot if both line is set to "All" and multiple powers
    if line == "All" and len(prct) > 1:
        return no_data_fig(
            "Cannot show all lines for multiple power selections!"
        )

    # Merge line/power columns and pivot the table
    line = None if line == "All" else float(line)
    # Filter df by all selected prct values
    prct = [float(p) for p in prct]
    df = df.copy()
    df = df[df["Power [%]"].isin(prct)]
    # Set prct = None, for multi-power, because (see next comment)
    prct = None if len(prct) > 1 else prct[0]
    # line and power cannot be both None
    df = get_power_over_time_data(df=df, line=line, power_prct=prct)

    # Convert dates
    df["Date"] = pd.to_datetime(df["Date"].astype(str).str[:8])

    # Create a plot with plotly
    group_col = df.columns[1] if input.line() == "All" else df.columns[2]
    wavelengths = np.unique(np.asarray(df[df.columns[1]]))
    # Create a color map if selection is "All" for lines
    color_map = (
        create_css_color_dict(wavelengths) if input.line() == "All" else {}
    )

    plot = px.line(
        df,
        x="Date",
        y="mW",
        color=group_col,
        line_group=group_col,
        line_dash=group_col,  # gives different dashes per group
        markers=True,
        hover_data={
            "Date": True,
            "mW": ":.3f",
            group_col: True,
        },
        color_discrete_map=color_map,
    )

    # Move legend to the right
    plot.update_layout(
        template="simple_white",
        legend={
            "yanchor": "top",
            "y": 1,
            "xanchor": "left",
            "x": 1.02,
        },
        margin={"r": 20},
        xaxis_title="",
        xaxis={
            "rangeselector": {
                "buttons": [
                    {
                        "count": 1,
                        "label": "1m",
                        "step": "month",
                        "stepmode": "backward",
                    },
                    {
                        "count": 6,
                        "label": "6m",
                        "step": "month",
                        "stepmode": "backward",
                    },
                    {
                        "count": 1,
                        "label": "1y",
                        "step": "year",
                        "stepmode": "backward",
                    },
                    {
                        "step": "all",
                    },
                ],  # list of dicts (for selecting ranges)
            },
            "rangeslider": {"visible": True},
            "type": "date",
        },
    )

    # Rotate x-axis labels
    # plot.update_xaxes(
    #     tickangle=45,
    #     # Reduce number of displayed ticks
    #     nticks=10,
    #     showgrid=False,
    #     title="",
    # )
    plot.update_yaxes(showgrid=True, gridcolor="lightgrey")

    # Custom hover template
    plot.update_traces(
        hovertemplate="<b>%{fullData.name}</b><br>"
        "Date: %{x|%Y%m%d}<br>"
        "mW: %{y:.3f}<extra></extra>"
    )
    return plot


def no_data_fig_simple(message: str = "No data to visualise!"):
    """Show a no data plot with matplotlib.

    Parameters
    ----------
    message : str
        To display in the plot.

    Returns
    -------
    matplot fig
    """
    fig, ax = plt.subplots()
    ax.text(0.5, 0.5, message, ha="center", va="center")
    ax.set_axis_off()
    return fig


def no_data_fig(message: str = "No data to visualise!"):
    """Show a no data plot with plotly.

    Parameters
    ----------
    message : str
        To display in the plot.

    Returns
    -------
    plotly.plot
    """
    fig = px.line(pd.DataFrame({"x": [], "y": []}), x="x", y="y")
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 20, "color": "gray"},
    )
    fig.update_layout(template="simple_white", showlegend=False)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return fig
