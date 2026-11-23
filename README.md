# MANTA Analysis

Browse and compare sensor recordings exported by the MANTA Android collector.

- On Windows, run `open_viewer.cmd` with Node.js installed. The viewer opens in your browser.
- On other platforms, run `node viewer/manta_viewer_server.cjs` and open the loopback URL it prints.
- Select datasets and a metric, then click **Download PNG** in **Distribution by dataset** to export that chart.
- To generate the SVG charts, run `python manta_plot.py --input Data --output manta_charts` with Python 3.10 or newer.

Run the commands from the repository root. `Data/` contains the original CSV recordings. Each filename keeps the collection timestamp and uses an English description of the recording. The CSV session names are translated into English. Sensor readings, timestamps, and other CSV fields are preserved.
