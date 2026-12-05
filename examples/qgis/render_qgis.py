"""Load HeatTwin3D tilesets into QGIS and render a 2D map and a 3D view to PNG (no GUI needed).

Run with the Python that ships with QGIS (>= 3.34), for example on Ubuntu 24.04:

    sudo apt install qgis python3-qgis xvfb
    QT_QPA_PLATFORM=offscreen python3 render_qgis.py 2d <tileset.json> out_2d.png
    xvfb-run -a python3 render_qgis.py 3d <tileset.json>[,<tileset2.json>] out_3d.png

<tileset.json> can be a local path or an http(s) URL, e.g. the public Ehingen model
https://waerme-kaelte-atlas.de/3d/data/ehingen/lod2/tileset_ellipsoid.json
(tileset_ellipsoid.json = every building on the plane h = 0, best without a terrain layer).

Options: --lon/--lat (view centre, default Ehingen old town), --half (2D half height in m),
--yaw/--pitch/--dist (3D camera). QGIS shows the geometry; it does not apply the
EXT_structural_metadata colouring of the CesiumJS / three.js viewers.
"""
import argparse
import os

from qgis.core import (QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsLayoutExporter,
                       QgsLayoutItemPage, QgsLayoutPoint, QgsLayoutSize, QgsMapRendererSequentialJob, QgsMapSettings,
                       QgsPointXY, QgsPrintLayout, QgsProject, QgsRectangle, QgsTiledSceneLayer, QgsVector3D)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor


def source(p: str) -> str:
    return f"url={p}" if p.startswith(("http://", "https://", "file://")) else f"url=file://{p}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["2d", "3d"])
    ap.add_argument("tilesets", help="one or more tileset.json paths/URLs, comma-separated")
    ap.add_argument("out")
    ap.add_argument("--lon", type=float, default=9.7235)
    ap.add_argument("--lat", type=float, default=48.2830)
    ap.add_argument("--half", type=float, default=450.0)
    ap.add_argument("--yaw", type=float, default=20.0)
    ap.add_argument("--pitch", type=float, default=55.0)
    ap.add_argument("--dist", type=float, default=900.0)
    a = ap.parse_args()

    QgsApplication.setPrefixPath("/usr", True)
    app = QgsApplication([], a.mode == "3d")
    app.initQgis()
    proj = QgsProject.instance()
    crs = QgsCoordinateReferenceSystem("EPSG:25832")
    proj.setCrs(crs)
    layers = []
    for i, p in enumerate(a.tilesets.split(",")):
        lyr = QgsTiledSceneLayer(source(p), f"tileset {i}", "cesiumtiles")
        if not lyr.isValid():
            raise SystemExit(f"QGIS could not open {p}: {lyr.error().summary()}")
        print(f"{p}: valid, CRS {lyr.crs().authid()}, extent {lyr.extent().toString(4)}")
        proj.addMapLayer(lyr)
        layers.append(lyr)
    c = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), crs, proj).transform(QgsPointXY(a.lon, a.lat))

    if a.mode == "2d":
        ms = QgsMapSettings()
        ms.setLayers(layers)
        ms.setDestinationCrs(crs)
        ms.setExtent(QgsRectangle(c.x() - a.half * 1.6, c.y() - a.half, c.x() + a.half * 1.6, c.y() + a.half))
        ms.setOutputSize(QSize(1600, 1000))
        ms.setBackgroundColor(QColor(245, 245, 240))
        job = QgsMapRendererSequentialJob(ms)
        job.start()
        job.waitForFinished()
        job.renderedImage().save(a.out)
    else:
        # the 3D scene classes are not in the 3.34 Python bindings; a print layout with a 3D map item is
        from qgis._3d import (Qgs3DMapSettings, QgsCameraPose, QgsDirectionalLightSettings, QgsLayoutItem3DMap,
                              QgsTiledSceneLayer3DRenderer)
        for lyr in layers:
            lyr.setRenderer3D(QgsTiledSceneLayer3DRenderer())
        ms = Qgs3DMapSettings()
        ms.setCrs(crs)
        ms.setOrigin(QgsVector3D(c.x(), c.y(), 0))
        ms.setLayers(layers)
        ms.setTransformContext(proj.transformContext())
        ms.setPathResolver(proj.pathResolver())
        ms.setMapThemeCollection(proj.mapThemeCollection())
        ms.setTerrainRenderingEnabled(False)
        light = QgsDirectionalLightSettings()
        light.setDirection(QgsVector3D(0.5, -1, -0.8))
        light.setIntensity(0.9)
        ms.setLightSources([light])
        layout = QgsPrintLayout(proj)
        layout.initializeDefaults()
        layout.pageCollection().page(0).setPageSize(QgsLayoutSize(320, 200))
        item = QgsLayoutItem3DMap(layout)
        layout.addLayoutItem(item)
        item.attemptMove(QgsLayoutPoint(0, 0))
        item.attemptResize(QgsLayoutSize(320, 200))
        item.setMapSettings(ms)
        pose = QgsCameraPose()
        pose.setCenterPoint(QgsVector3D(0, 0, 0))
        pose.setDistanceFromCenterPoint(a.dist)
        pose.setPitchAngle(a.pitch)
        pose.setHeadingAngle(a.yaw)
        item.setCameraPose(pose)
        s = QgsLayoutExporter.ImageExportSettings()
        s.dpi = 127
        QgsLayoutExporter(layout).exportToImage(a.out, s)
    print("saved", a.out)
    os._exit(0)   # skip the QGIS/Qt3D teardown, which can crash after a headless export


if __name__ == "__main__":
    main()
