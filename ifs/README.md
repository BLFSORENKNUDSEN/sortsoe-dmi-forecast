# ECMWF IFS for Strandvejr
ECMWF Open Data, IFS operational control at 0.25 degrees. The grid covers -12 to 38 degrees east and 35 to 72 degrees north, identical to the GFS modelcenter. The generator selects seven GRIB messages per forecast time using ECMWF indexes and HTTP byte ranges. Instantaneous total precipitation rate is expressed in mm/h water equivalent; the gust is the maximum over its model interval. Other units and binary format match GFS.

The complete 00/12 UTC cycles provide 60 six-hourly frames (+6 to +360h) and the 06/18 UTC cycles provide 24 (+6 to +144h). The latest complete cycle is chosen, not necessarily the longest horizon. The data workflow runs four times daily, publishing only a complete validated forecast to refs/heads/ifs-data. An earlier cycle remains available if a download fails. No credentials/API key for ECMWF needed.

Source: ECMWF, https://www.ecmwf.int/en/forecasts/datasets/open-data, CC BY 4.0, cropped and converted by Strandvejr.
