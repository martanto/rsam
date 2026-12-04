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
    )

    rsam.run().plot()


if __name__ == "__main__":
    main()
