# NRCD Zenodo data (optional)

**Not required** to use the `nrcd` package. Download only for the optional load example:

**https://zenodo.org/records/22077479**  
DOI: [10.5281/zenodo.22077479](https://doi.org/10.5281/zenodo.22077479)  
Copyright: National Running Club Database, LLC  
License: [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)

Cite the dataset separately from the paper:

> Jonathan A. Karr Jr, Ben Darden, Nicholas Pell, and Ryan M. Fryer. 2026. *NRCD Dataset* (Version 2.1.0). Zenodo. https://doi.org/10.5281/zenodo.22077479

v2.1.0 units used by this package:

- `meet.altitude` is **feet** (Flagstaff 6910, Colorado Springs 6009, South Bend 692), even if an older dataset note says meters. `course_details.altitude` is empty in this export.
- `estimated_course_distance` is usually **meters**. A few rows store miles (meet 1132 Half Marathon is `13.3`). The package converts a bare long-race length of 100 or less when miles or kilometers match the listed event distance, and warns. Sprint and hurdle lengths such as 60 m and 200 m stay in meters.

Place CSV files here, then run `python examples/load_dataset_example.py`.
