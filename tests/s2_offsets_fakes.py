"""Network-free search and load fakes for the offsets subject of the Sentinel-2 engine."""

import datetime as dt
from typing import Any

import numpy as np
import pandas as pd
import pystac
import xarray as xr
from odc.geo import geom as odc_geom
from odc.geo.geobox import GeoBox
from odc.geo.xr import xr_zeros

ITEM = pystac.Item(
    id="item-1",
    geometry=None,
    bbox=None,
    datetime=dt.datetime(2021, 8, 1, 2, tzinfo=dt.UTC),
    properties={},
)
TIMES = pd.to_datetime(["2021-08-01", "2021-08-11", "2021-08-21", "2021-09-01"])


def one_item_search(*args: Any, **kwargs: Any) -> pystac.ItemCollection:
    return pystac.ItemCollection([ITEM])


def grid_load(
    items: Any, bands: Any, *, crs: Any, resolution: Any, bbox: Any, **kwargs: Any
) -> xr.Dataset:
    gbox = GeoBox.from_geopolygon(odc_geom.box(*bbox, "epsg:4326"), resolution=resolution, crs=crs)
    template = xr_zeros(gbox, dtype="float32").expand_dims(time=TIMES)
    ds = xr.Dataset(
        {
            "nbart_red": template.copy(data=np.full(template.shape, 0.1, dtype="float32")),
            "nbart_nir_1": template.copy(data=np.full(template.shape, 0.4, dtype="float32")),
        }
    )
    ds.attrs.update({"geoframe:scaled": "true", "geoframe:item_ids": "item-1", "geoframe:crs": crs})
    return ds
