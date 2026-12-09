from rsam import RSAM


def main():
    rsam = RSAM(
        station="OJN",
        channel="EHZ",
        location="00",
        network="VG",
        start_date="2025-01-01",
        end_date="2025-01-31",
        sds_dir=r"D:\Data\OJN",
        overwrite=False,
        n_jobs=4,
        verbose=True,
    )

    rsam.filter(
        lower_freq=5,
        higher_freq=16,
        corners=4,
    )

    rsam.run()

    rsam.plot(
        title="RSAM for OJN station",
        width=12,
        height=3,
        median_hour="6h",
        median_hour_color="red",
        median_day="1d",
        median_day_color="blue",
        x_days_interval=2,
        x_label_fontsize=6,
        x_label_rotation=-15,
        y_min=0,
        y_max=250,
        y_label_fontsize=6,
        marker_symbol="o",
        marker_size=2,
        marker_color="black",
        marker_alpha=0.1,
        legend_n_cols=4,
        legend_fontsize=6,
        eruption_dates=["2025-01-04", "2025-01-11"],
        file_type="png",
    )


if __name__ == "__main__":
    main()
