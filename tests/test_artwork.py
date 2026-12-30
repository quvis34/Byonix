"""Rendering checks for the launcher banner. No display server required."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtCore import QRect, Qt
from artwork import banner_picture, draw_scene, _planet
import main
import setup_byonix as s


class BannerArtwork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_every_banner_image_loads_and_is_packaged(self):
        root = Path(__file__).resolve().parents[1] / 'assets/banners'
        files = sorted(path for path in root.iterdir() if path.is_file())
        manifest = {Path(name).name for name in s.APP_FILES if name.startswith('assets/banners/')}
        self.assertEqual({path.name for path in files}, manifest)
        self.assertEqual(len(files), 41)
        for path in files:
            self.assertIn(path.suffix.lower(), ('.png', '.jpg', '.jpeg'), path.name)
            image = QImage(str(path))
            self.assertEqual((image.width(), image.height()), (480, 180), path.name)
            pixmap = main.banner_pixmap(path)
            self.assertFalse(pixmap.isNull(), path.name)
            self.assertEqual((pixmap.width(), pixmap.height()), (160, 60), path.name)

    def test_scale_and_anchor(self):
        for dpr in (1, 1.25, 1.5, 2):
            art = banner_picture(1,265,dpr)
            self.assertAlmostEqual(art.width()/art.height(), 3.2, delta=.004)
            regions = []
            for width in (852, 932, 1720):
                # Render without the labels to check the artwork independently.
                target = QImage(round(width*dpr),round(265*dpr),QImage.Format.Format_RGB32)
                target.setDevicePixelRatio(dpr)
                target.fill(QColor('magenta'))
                painter = QPainter(target)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                draw_scene(painter, QRect(0,0,width,265), art)
                painter.end()
                self.assertEqual(target.pixelColor(0,30),QColor('#11141e'))
                side = round(370*dpr)
                regions.append(target.copy(target.width()-side,0,side,target.height()))
            self.assertTrue(regions[0] == regions[1] == regions[2],dpr)

    def test_round_globe_and_occlusion(self):
        image = QImage(400,400,QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        with patch("artwork._rings"):
            _planet(painter,200,200,84)
        painter.end()
        for x,y in ((200,117),(200,282),(117,200),(282,200)):
            self.assertGreater(image.pixelColor(x,y).alpha(),200)
        for x,y in ((200,114),(200,286),(114,200),(286,200)):
            self.assertEqual(image.pixelColor(x,y).alpha(),0)
        # Far arc should be completely occluded. Near arc should cross the globe.
        with_rings = QImage(400,400,QImage.Format.Format_ARGB32_Premultiplied)
        with_rings.fill(Qt.GlobalColor.transparent)
        painter = QPainter(with_rings)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _planet(painter,200,200,84)
        painter.end()
        self.assertEqual(with_rings.pixelColor(192,172), image.pixelColor(192,172))
        self.assertGreater(with_rings.pixelColor(208,228).lightness(),
                           image.pixelColor(208,228).lightness()+90)
