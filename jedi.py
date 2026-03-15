import os
import cv2
import mediapipe as mp
import time
from array import array
from collections import deque
import threading
import queue
import unicodedata
import math
import numpy as np
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from dotenv import load_dotenv, set_key, unset_key
import sys
## OPTIMIZATION: Import 'platform' with an alias to avoid namespace conflicts with OpenGL.
import platform as sys_platform
import joblib
import sklearn

from google.protobuf import message_factory as _pb_message_factory
from google.protobuf import symbol_database as _pb_symbol_database

from PySide6.QtWidgets import (QApplication, QMainWindow, QLabel, QWidget, QVBoxLayout,
                             QHBoxLayout, QSizePolicy, QDialog, QLineEdit,
                             QPushButton, QFormLayout, QDialogButtonBox)
from PySide6.QtGui import QImage, QPixmap, QKeyEvent, QAction, QResizeEvent, QDesktopServices, QColor, QPainter, QFont, QFontMetricsF
from PySide6.QtCore import QTimer, Qt, QSize, Signal, QObject, QUrl
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from OpenGL.GL import *

import psutil
import colorama

from typing import List, Tuple, Optional, Dict, Any, Deque, Set, Generic, TypeVar

colorama.init(autoreset=True)

# Ensure protobuf uses non-deprecated API to avoid runtime warnings.
def _patch_protobuf_getprototype() -> None:
    current = _pb_symbol_database.SymbolDatabase.GetPrototype
    if getattr(current, '__name__', '') == '_tunejedi_get_prototype_no_warning':
        return
    def _tunejedi_get_prototype_no_warning(self, descriptor):
        return _pb_message_factory.GetMessageClass(descriptor)
    _pb_symbol_database.SymbolDatabase.GetPrototype = _tunejedi_get_prototype_no_warning

_patch_protobuf_getprototype()

class ConsoleColors:
    HEADER = colorama.Fore.MAGENTA + colorama.Style.BRIGHT
    OKBLUE = colorama.Fore.BLUE + colorama.Style.BRIGHT
    OKCYAN = colorama.Fore.CYAN + colorama.Style.BRIGHT
    OKGREEN = colorama.Fore.GREEN + colorama.Style.BRIGHT
    WARNING = colorama.Fore.YELLOW + colorama.Style.BRIGHT
    FAIL = colorama.Fore.RED + colorama.Style.BRIGHT
    ENDC = colorama.Style.RESET_ALL
    BOLD = colorama.Style.BRIGHT
    INFO_LABEL = colorama.Fore.CYAN
    SUCCESS_LABEL = colorama.Fore.GREEN
    WARNING_LABEL = colorama.Fore.YELLOW
    ERROR_LABEL = colorama.Fore.RED
    CRITICAL_LABEL = colorama.Fore.RED + colorama.Style.BRIGHT
    DEBUG_LABEL = colorama.Fore.BLUE
    STATUS_LABEL = colorama.Fore.MAGENTA

def _print_colored(message: str, label: str, color_style: str, main_color_style: str = ""):
    print(f"{color_style}{label}:{ConsoleColors.ENDC} {main_color_style or ''}{message}{ConsoleColors.ENDC}")

def print_info(message: str): _print_colored(message, "INFO", ConsoleColors.INFO_LABEL, ConsoleColors.OKCYAN)
def print_success(message: str): _print_colored(message, "SUCCESS", ConsoleColors.SUCCESS_LABEL, ConsoleColors.OKGREEN)
def print_warning(message: str): _print_colored(message, "WARNING", ConsoleColors.WARNING_LABEL, ConsoleColors.WARNING)
def print_error(message: str): _print_colored(message, "ERROR", ConsoleColors.ERROR_LABEL, ConsoleColors.FAIL)
def print_critical(message: str): _print_colored(message, "CRITICAL", ConsoleColors.CRITICAL_LABEL, ConsoleColors.FAIL + ConsoleColors.BOLD)
def print_debug(message: str): _print_colored(message, "DEBUG", ConsoleColors.DEBUG_LABEL, ConsoleColors.OKBLUE)
def print_status(message: str): print(f"{ConsoleColors.STATUS_LABEL}{message}{ConsoleColors.ENDC}")
def print_header(message: str): print(f"\n{ConsoleColors.HEADER}--- {message} ---{ConsoleColors.ENDC}")

qt_app: Optional[QApplication] = None
main_qt_window: Optional['MainWindow'] = None
history_qt_window: Optional['HistoryWindow'] = None
processor_tid_global: Optional[threading.Thread] = None
cam_global: Optional['CameraReader'] = None

class ApplicationCloser(QObject):
    close_signal = Signal()

app_closer = ApplicationCloser()

def exit_with_message(message: str, exit_code: int = 1, level: str = "CRITICAL"):
    global qt_app, stop_event, app_closer
    if level.upper() == "CRITICAL": print_critical(message)
    elif level.upper() == "ERROR": print_error(message)
    else: _print_colored(message, level.upper(), ConsoleColors.FAIL)
    if 'stop_event' in globals() and stop_event: stop_event.set()
    if qt_app:
        print_info(" Attempting to close Qt application.")
        app_closer.close_signal.emit()
    if qt_app:
        QTimer.singleShot(100, lambda: sys.exit(exit_code))
    else:
        sys.exit(exit_code)

_executable_file_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
dotenv_path: str = os.path.join(_executable_file_dir, '.env')
application_path_for_bundled_data: str
if getattr(sys, 'frozen', False): application_path_for_bundled_data = sys._MEIPASS
else: application_path_for_bundled_data = os.path.dirname(os.path.abspath(__file__))
WINDOW_NAME: str = 'Spotify Jedi v4.0'
HISTORY_PANEL_TITLE: str = 'History'
ORIGINAL_REQUESTED_CAM_WIDTH = 640
ORIGINAL_REQUESTED_CAM_HEIGHT = 360
REQUESTED_CAM_WIDTH = ORIGINAL_REQUESTED_CAM_WIDTH
REQUESTED_CAM_HEIGHT = ORIGINAL_REQUESTED_CAM_HEIGHT
is_env_file_missing_or_invalid = False
env_file_exists_on_start = os.path.exists(dotenv_path)
if env_file_exists_on_start:
    load_dotenv(dotenv_path=dotenv_path, override=True)
    print_success(f".env loaded successfully from {dotenv_path}")
    env_win_width_str = os.getenv("WIN_WIDTH")
    env_win_height_str = os.getenv("WIN_HEIGHT")
    if env_win_width_str and env_win_height_str:
        try:
            env_win_width = int(env_win_width_str)
            env_win_height = int(env_win_height_str)
            if env_win_width > 0 and env_win_height > 0:
                REQUESTED_CAM_WIDTH = env_win_width
                REQUESTED_CAM_HEIGHT = env_win_height
                print_info(f"Using dimensions from .env: WIN_WIDTH={REQUESTED_CAM_WIDTH}, WIN_HEIGHT={REQUESTED_CAM_HEIGHT}")
            else:
                is_env_file_missing_or_invalid = True
                print_warning(f"Invalid dimensions in .env. Falling back to {REQUESTED_CAM_WIDTH}x{REQUESTED_CAM_HEIGHT}.")
        except ValueError:
            is_env_file_missing_or_invalid = True
            print_warning(f"Dimensions in .env are not numbers. Falling back to {REQUESTED_CAM_WIDTH}x{REQUESTED_CAM_HEIGHT}.")
    else:
        is_env_file_missing_or_invalid = True
        print_warning(f"Incomplete WIN_WIDTH/WIN_HEIGHT in .env. Falling back to {REQUESTED_CAM_WIDTH}x{REQUESTED_CAM_HEIGHT}.")
else:
    is_env_file_missing_or_invalid = True
    print_warning(f".env file not found at {dotenv_path}. Using default dimensions: {REQUESTED_CAM_WIDTH}x{REQUESTED_CAM_HEIGHT}")
if not env_file_exists_on_start:
    try:
        with open(dotenv_path, 'a'): os.utime(dotenv_path, None)
        print_info(f"Created empty .env file at: {dotenv_path}")
    except IOError as e:
        print_error(f"Failed to create .env file: {e}. Default dimensions might not be saved.")
        is_env_file_missing_or_invalid = False
if is_env_file_missing_or_invalid:
    try:
        set_key(dotenv_path, "WIN_WIDTH", str(REQUESTED_CAM_WIDTH), quote_mode="never", export=False)
        set_key(dotenv_path, "WIN_HEIGHT", str(REQUESTED_CAM_HEIGHT), quote_mode="never", export=False)
        print_success(f"Saved default/corrected dimensions to .env: WIN_WIDTH={REQUESTED_CAM_WIDTH}, WIN_HEIGHT={REQUESTED_CAM_HEIGHT}")
        load_dotenv(dotenv_path=dotenv_path, override=True)
    except Exception as e: print_error(f"Failed to save WIN_WIDTH/WIN_HEIGHT to .env: {e}.")

CLIENT_ID: Optional[str] = None
CLIENT_SECRET: Optional[str] = None
REDIRECT_URI: Optional[str] = None
DEFAULT_SPOTIPY_CLIENT_ID: str = ""
DEFAULT_SPOTIPY_CLIENT_SECRET: str = ""
DEFAULT_SPOTIPY_REDIRECT_URI: str = ""
sp: Optional[spotipy.Spotify] = None
MODEL_DIR: str = os.path.join(application_path_for_bundled_data, 'gesture_model')
MODEL_PATH: str = os.path.join(MODEL_DIR, 'gesture_svm_model.joblib')
LABEL_ENCODER_PATH: str = os.path.join(MODEL_DIR, 'gesture_label_encoder.joblib')
SCALER_PATH: str = os.path.join(MODEL_DIR, 'gesture_scaler.joblib')

class OpenGLVideoWidget(QOpenGLWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.video_frame = None
        self.draw_data = {'rects': [], 'lines': [], 'circles': [], 'texts': [], 'frame_size': (1, 1)}
        self.frame_width = 1
        self.frame_height = 1
        self.texture_id = 0
        self.hud_texture_id = 0
        self.video_shader_program = 0
        self.hud_shader_program = 0
        self.overlay_shader_program = 0
        self.video_vbo = 0
        self.video_vao = 0
        self.overlay_vbo = 0
        self.overlay_vao = 0
        self.video_texture_uniform_loc = -1
        self.hud_texture_uniform_loc = -1
        self.overlay_projection_loc = -1
        self.overlay_color_loc = -1
        self.overlay_buffer_capacity = 0
        self.hud_texture_data: Optional[bytes] = None
        self.hud_texture_dirty = False
        self.hud_has_content = False
        self.hud_signature: Optional[Tuple[Any, ...]] = None
        self.cached_projection_matrix = self.get_projection_matrix()
        self.video_quad_vertices = np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype=np.float32)

    def set_frame(self, frame: Optional[np.ndarray]):
        if frame is not None:
            self.video_frame = frame
            if self.frame_height != frame.shape[0] or self.frame_width != frame.shape[1]:
                self.frame_height, self.frame_width = frame.shape[:2]
                if self.texture_id > 0:
                    self.update_texture_storage()
            self.update()

    def set_draw_data(self, data: Dict):
        self.draw_data = data
        self._prepare_hud_texture_data()

    def initializeGL(self):
        print_info(f"OpenGL Vendor: {glGetString(GL_VENDOR).decode()}")
        print_info(f"OpenGL Renderer: {glGetString(GL_RENDERER).decode()}")
        print_info(f"OpenGL Version: {glGetString(GL_VERSION).decode()}")
        print_info(f"GLSL Version: {glGetString(GL_SHADING_LANGUAGE_VERSION).decode()}")
        self.video_shader_program = self.compile_shaders(self.video_vertex_shader(), self.video_fragment_shader())
        self.hud_shader_program = self.compile_shaders(self.hud_vertex_shader(), self.video_fragment_shader())
        self.overlay_shader_program = self.compile_shaders(self.overlay_vertex_shader(), self.overlay_fragment_shader())
        self.video_texture_uniform_loc = glGetUniformLocation(self.video_shader_program, "video_texture")
        self.hud_texture_uniform_loc = glGetUniformLocation(self.hud_shader_program, "video_texture")
        self.overlay_projection_loc = glGetUniformLocation(self.overlay_shader_program, "projection")
        self.overlay_color_loc = glGetUniformLocation(self.overlay_shader_program, "color")
        self.texture_id = glGenTextures(1)
        self.hud_texture_id = glGenTextures(1)
        self.update_texture_storage()

        self.video_vbo = glGenBuffers(1)
        self.video_vao = glGenVertexArrays(1)
        glBindVertexArray(self.video_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.video_vbo)
        glBufferData(GL_ARRAY_BUFFER, self.video_quad_vertices.nbytes, self.video_quad_vertices, GL_STATIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, None)

        self.overlay_vbo = glGenBuffers(1)
        self.overlay_vao = glGenVertexArrays(1)
        glBindVertexArray(self.overlay_vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.overlay_vbo)
        glBufferData(GL_ARRAY_BUFFER, 0, None, GL_DYNAMIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, None)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glBindVertexArray(0)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

    def update_texture_storage(self):
        glBindTexture(GL_TEXTURE_2D, self.texture_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB, self.frame_width, self.frame_height, 0, GL_BGR, GL_UNSIGNED_BYTE, None)
        glBindTexture(GL_TEXTURE_2D, 0)
        glBindTexture(GL_TEXTURE_2D, self.hud_texture_id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, self.frame_width, self.frame_height, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        glBindTexture(GL_TEXTURE_2D, 0)
        self.cached_projection_matrix = self.get_projection_matrix()
        print_debug(f"OpenGL texture storage updated for {self.frame_width}x{self.frame_height}")

    def paintGL(self):
        glClearColor(0.0, 0.0, 0.0, 1.0)
        glClear(GL_COLOR_BUFFER_BIT)
        if self.video_frame is None: return
        glUseProgram(self.video_shader_program)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.texture_id)
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, self.frame_width, self.frame_height, GL_BGR, GL_UNSIGNED_BYTE, self.video_frame)
        glUniform1i(self.video_texture_uniform_loc, 0)
        glBindVertexArray(self.video_vao)
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        glBindTexture(GL_TEXTURE_2D, 0)
        glUseProgram(self.overlay_shader_program)
        glUniformMatrix4fv(self.overlay_projection_loc, 1, GL_FALSE, self.cached_projection_matrix)
        glBindVertexArray(self.overlay_vao)
        self.draw_primitives()
        glBindVertexArray(0)
        glBindBuffer(GL_ARRAY_BUFFER, 0)
        glUseProgram(0)
        self.draw_hud_texture()

    def draw_primitives(self):
        glBindBuffer(GL_ARRAY_BUFFER, self.overlay_vbo)
        rect_fill_batches: Dict[Tuple[Tuple[int, int, int], float], array] = {}
        rect_outline_batches: Dict[Tuple[Tuple[int, int, int], float], array] = {}
        line_batches: Dict[Tuple[Tuple[int, int, int], int], array] = {}
        circle_batches: Dict[Tuple[Tuple[int, int, int], float], array] = {}

        def extend_batch(target_batches: Dict[Any, array], batch_key: Any, vertices: np.ndarray) -> None:
            if vertices.size == 0:
                return
            target_batches.setdefault(batch_key, array('f')).frombytes(vertices.astype(np.float32, copy=False).tobytes())

        for x, y, w, h, color, filled, alpha in self.draw_data['rects']:
            if w <= 0 or h <= 0:
                continue
            batch_key = (color, alpha)
            if filled:
                rect_fill_batches.setdefault(batch_key, array('f')).extend((
                    x, y, x + w, y, x, y + h,
                    x + w, y, x + w, y + h, x, y + h
                ))
            else:
                rect_outline_batches.setdefault(batch_key, array('f')).extend((
                    x, y, x + w, y,
                    x + w, y, x + w, y + h,
                    x + w, y + h, x, y + h,
                    x, y + h, x, y
                ))

        for verts_raw, color, thickness in self.draw_data['lines']:
            vertices = np.asarray(verts_raw, dtype=np.float32).reshape(-1, 2)
            if vertices.size == 0:
                continue
            extend_batch(line_batches, (color, thickness), vertices)

        for verts_raw, color, radius in self.draw_data['circles']:
            vertices = np.asarray(verts_raw, dtype=np.float32).reshape(-1, 2)
            if vertices.size == 0:
                continue
            extend_batch(circle_batches, (color, float(radius)), vertices)

        for (color, alpha), flat_vertices in rect_fill_batches.items():
            self._draw_vertex_batch(np.frombuffer(flat_vertices, dtype=np.float32).reshape(-1, 2), color, alpha, GL_TRIANGLES)

        for (color, alpha), flat_vertices in rect_outline_batches.items():
            self._draw_vertex_batch(np.frombuffer(flat_vertices, dtype=np.float32).reshape(-1, 2), color, alpha, GL_LINES)

        for (color, thickness), flat_vertices in line_batches.items():
            glLineWidth(thickness)
            self._draw_vertex_batch(np.frombuffer(flat_vertices, dtype=np.float32).reshape(-1, 2), color, 1.0, GL_LINES)

        if circle_batches:
            glEnable(GL_POINT_SMOOTH)
            for (color, radius), flat_vertices in circle_batches.items():
                glPointSize(max(radius * 2, 1.0))
                self._draw_vertex_batch(np.frombuffer(flat_vertices, dtype=np.float32).reshape(-1, 2), color, 1.0, GL_POINTS)
            glDisable(GL_POINT_SMOOTH)

    def _draw_vertex_batch(self, vertices: np.ndarray, color: Tuple[int, int, int], alpha: float, mode: int) -> None:
        if vertices.size == 0:
            return
        self._ensure_overlay_buffer_capacity(vertices.nbytes)
        glUniform4f(self.overlay_color_loc, color[2] / 255.0, color[1] / 255.0, color[0] / 255.0, alpha)
        glBufferSubData(GL_ARRAY_BUFFER, 0, vertices.nbytes, vertices)
        glDrawArrays(mode, 0, vertices.shape[0])

    def _ensure_overlay_buffer_capacity(self, required_bytes: int) -> None:
        if required_bytes <= self.overlay_buffer_capacity:
            return
        new_capacity = max(1024, self.overlay_buffer_capacity or 1024)
        while new_capacity < required_bytes:
            new_capacity *= 2
        glBufferData(GL_ARRAY_BUFFER, new_capacity, None, GL_DYNAMIC_DRAW)
        self.overlay_buffer_capacity = new_capacity

    def _prepare_hud_texture_data(self) -> None:
        text_items = self.draw_data.get('texts')
        frame_w, frame_h = self.draw_data.get('frame_size', (self.frame_width, self.frame_height))
        if not text_items or frame_w <= 0 or frame_h <= 0:
            self.hud_texture_data = None
            self.hud_texture_dirty = False
            self.hud_has_content = False
            self.hud_signature = None
            return
        signature = (frame_w, frame_h, tuple(text_items))
        if signature == self.hud_signature:
            return
        hud_image = QImage(frame_w, frame_h, QImage.Format.Format_ARGB32_Premultiplied)
        hud_image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(hud_image)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        try:
            for text, x, y, text_color, pixel_size, bg_color, padding, text_w, text_h, text_ascent in text_items:
                font = get_hud_font(pixel_size)
                painter.setFont(font)
                bg_x = max(0, int(x - padding))
                bg_y = max(0, int(y - text_ascent - padding))
                bg_w = min(frame_w - bg_x, int(text_w + 2 * padding))
                bg_h = min(frame_h - bg_y, int(text_h + 2 * padding))
                if bg_w > 0 and bg_h > 0:
                    painter.fillRect(bg_x, bg_y, bg_w, bg_h, bgr_to_qcolor(bg_color))
                painter.setPen(bgr_to_qcolor(text_color))
                painter.drawText(int(x), int(y), text)
        finally:
            painter.end()
        hud_image_rgba = hud_image.convertToFormat(QImage.Format.Format_RGBA8888)
        bits = hud_image_rgba.bits()
        image_size_bytes = hud_image_rgba.sizeInBytes()
        if hasattr(bits, "setsize"):
            bits.setsize(image_size_bytes)
            self.hud_texture_data = bytes(bits)
        else:
            self.hud_texture_data = bytes(bits[:image_size_bytes])
        self.hud_texture_dirty = True
        self.hud_has_content = True
        self.hud_signature = signature

    def draw_hud_texture(self) -> None:
        if not self.hud_has_content:
            return
        if self.hud_texture_dirty and self.hud_texture_data is not None:
            glBindTexture(GL_TEXTURE_2D, self.hud_texture_id)
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, self.frame_width, self.frame_height, GL_RGBA, GL_UNSIGNED_BYTE, self.hud_texture_data)
            glBindTexture(GL_TEXTURE_2D, 0)
            self.hud_texture_dirty = False
        glUseProgram(self.hud_shader_program)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.hud_texture_id)
        glUniform1i(self.hud_texture_uniform_loc, 0)
        glBindVertexArray(self.video_vao)
        glDrawArrays(GL_TRIANGLE_STRIP, 0, 4)
        glBindVertexArray(0)
        glBindTexture(GL_TEXTURE_2D, 0)
        glUseProgram(0)

    def get_projection_matrix(self):
        left, right, bottom, top = 0, self.frame_width, self.frame_height, 0
        return np.array([
            [2.0/(right-left), 0, 0, -(right+left)/(right-left)],
            [0, 2.0/(top-bottom), 0, -(top+bottom)/(top-bottom)],
            [0, 0, -1, 0], [0, 0, 0, 1]
        ], dtype=np.float32).flatten(order='F')

    def resizeGL(self, w, h): glViewport(0, 0, w, h)

    def compile_shaders(self, vs_source, fs_source):
        vs = glCreateShader(GL_VERTEX_SHADER)
        glShaderSource(vs, vs_source)
        glCompileShader(vs)
        if not glGetShaderiv(vs, GL_COMPILE_STATUS): raise RuntimeError(glGetShaderInfoLog(vs))
        fs = glCreateShader(GL_FRAGMENT_SHADER)
        glShaderSource(fs, fs_source)
        glCompileShader(fs)
        if not glGetShaderiv(fs, GL_COMPILE_STATUS): raise RuntimeError(glGetShaderInfoLog(fs))
        program = glCreateProgram()
        glAttachShader(program, vs)
        glAttachShader(program, fs)
        glLinkProgram(program)
        if not glGetProgramiv(program, GL_LINK_STATUS): raise RuntimeError(glGetProgramInfoLog(program))
        glDeleteShader(vs)
        glDeleteShader(fs)
        return program

    def video_vertex_shader(self): return """#version 330 core
        layout (location = 0) in vec2 aPos; out vec2 TexCoords;
        void main() { gl_Position = vec4(aPos.x, aPos.y, 0.0, 1.0); TexCoords = vec2(1.0 - ((aPos.x + 1.0) / 2.0), (1.0 - aPos.y) / 2.0); }"""
    def hud_vertex_shader(self): return """#version 330 core
        layout (location = 0) in vec2 aPos; out vec2 TexCoords;
        void main() { gl_Position = vec4(aPos.x, aPos.y, 0.0, 1.0); TexCoords = vec2((aPos.x + 1.0) / 2.0, (1.0 - aPos.y) / 2.0); }"""
    def video_fragment_shader(self): return """#version 330 core
        out vec4 FragColor; in vec2 TexCoords; uniform sampler2D video_texture;
        void main() { FragColor = texture(video_texture, TexCoords); }"""
    def overlay_vertex_shader(self): return """#version 330 core
        layout (location = 0) in vec2 aPos; uniform mat4 projection;
        void main() { gl_Position = projection * vec4(aPos.x, aPos.y, 0.0, 1.0); }"""
    def overlay_fragment_shader(self): return """#version 330 core
        out vec4 FragColor; uniform vec4 color; void main() { FragColor = color; }"""

class SpotifyLoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(" Spotify API First Time Configuration (Required)")
        self.setModal(True)
        self.layout = QVBoxLayout(self)
        self.info_label = QLabel()
        self.info_label.setTextFormat(Qt.TextFormat.RichText)
        self.info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.info_label.setOpenExternalLinks(True)
        self.info_label.setText(
            "Login to your <a href='https://developer.spotify.com/dashboard/'>Spotify Developer Dashboard</a>."
            "<br>Create new application to get your:"
            "<br>Client ID, Client Secret and Redirect URI."
            "<br>Follow console instruction to get your Spotify authorization link."
            "<br>For help check Spotify Documentation or ask any AI."
            )
        self.info_label.setWordWrap(True)
        self.layout.addWidget(self.info_label)
        self.form_widget = QWidget()
        self.form_layout = QFormLayout(self.form_widget)
        self.client_id_edit = QLineEdit(self)
        self.client_id_edit.setPlaceholderText("Enter Spotify Client ID")
        self.form_layout.addRow("Client ID:", self.client_id_edit)
        self.client_secret_edit = QLineEdit(self)
        self.client_secret_edit.setPlaceholderText("Enter Spotify Client Secret")
        self.client_secret_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.form_layout.addRow("Client Secret:", self.client_secret_edit)
        self.redirect_uri_edit = QLineEdit(self)
        self.redirect_uri_edit.setPlaceholderText("e.g. http://127.0.0.1:8888/callback")
        self.form_layout.addRow("Redirect URI:", self.redirect_uri_edit)
        self.layout.addWidget(self.form_widget)
        self.button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        self.layout.addWidget(self.button_box)
        self.setLayout(self.layout)
        _client_id_env = os.getenv("SPOTIPY_CLIENT_ID", DEFAULT_SPOTIPY_CLIENT_ID)
        _client_secret_env = os.getenv("SPOTIPY_CLIENT_SECRET", DEFAULT_SPOTIPY_CLIENT_SECRET)
        _redirect_uri_env = os.getenv("SPOTIPY_REDIRECT_URI", DEFAULT_SPOTIPY_REDIRECT_URI)
        if _client_id_env: self.client_id_edit.setText(_client_id_env)
        if _client_secret_env: self.client_secret_edit.setText(_client_secret_env)
        if _redirect_uri_env: self.redirect_uri_edit.setText(_redirect_uri_env)
        self.resize(600, 300)

class CameraReader:
    def __init__(self, src: int = 0, width: int = 640, height: int = 360, fps: int = 60, backend: Optional[int] = None):
        self.src: int = src
        self.width: int = width
        self.height: int = height
        self.actual_width: int = width
        self.actual_height: int = height
        self.fps_requested: int = fps
        self.backend: Optional[int] = backend
        self.thread: Optional[threading.Thread] = None
        self.lock: threading.Lock = threading.Lock()
        self.grabbed: bool = False
        self.frame: Optional[np.ndarray] = None
        self.stopped: bool = False
        if self.backend is not None:
            self.stream: cv2.VideoCapture = cv2.VideoCapture(self.src, self.backend)
        else:
            self.stream: cv2.VideoCapture = cv2.VideoCapture(self.src)
        if not self.stream.isOpened():
            raise RuntimeError(f" Cannot open camera {self.src} with backend {self.backend}")
        self.stream.set(cv2.CAP_PROP_FRAME_WIDTH, float(self.width))
        self.stream.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self.height))
        self.stream.set(cv2.CAP_PROP_FPS, float(self.fps_requested))
        self.stream.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.actual_width = int(self.stream.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.actual_height = int(self.stream.get(cv2.CAP_PROP_FRAME_HEIGHT))
        print_info(f" Camera requested {self.width}x{self.height}, got {self.actual_width}x{self.actual_height}.")
        grabbed, frame = self._grab_and_retrieve_frame()
        if not grabbed or frame is None:
            self.stream.release()
            raise RuntimeError(f" Failed to grab initial frame from camera {self.src} after settings.")
        with self.lock:
            self.grabbed = grabbed
            self.frame = frame
    def _grab_and_retrieve_frame(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.stream.isOpened():
            return False, None
        grabbed = self.stream.grab()
        if not grabbed:
            return False, None
        retrieved, frame = self.stream.retrieve()
        if not retrieved or frame is None:
            return False, None
        return True, frame
    def get_actual_dimensions(self) -> Tuple[int, int]:
        return self.actual_width, self.actual_height
    def start(self) -> 'CameraReader':
        self.stopped = False
        self.thread = threading.Thread(target=self.update, daemon=True, name="CameraReaderThread")
        self.thread.start()
        return self
    def update(self) -> None:
        while not self.stopped:
            if self.stream.isOpened():
                grabbed, frame = self._grab_and_retrieve_frame()
                with self.lock:
                    if grabbed and frame is not None:
                        self.grabbed = True
                        self.frame = frame
                    else:
                        self.grabbed = False
            else:
                print_error(" Camera stream unexpectedly closed in CameraReader update loop.")
                self.stopped = True; break
    def read(self) -> Optional[np.ndarray]:
        with self.lock:
            if not self.grabbed or self.frame is None:
                return None
            # OpenCV returns a new array for each captured frame, so returning the
            # current reference avoids an extra full-frame copy in the hot path.
            return self.frame
    def stop(self) -> None:
        self.stopped = True
        if self.thread is not None and self.thread.is_alive(): self.thread.join(timeout=2.0)
        if self.stream is not None and self.stream.isOpened(): self.stream.release()

class DeadZoneManager:
    def __init__(self, fixed_height: int):
        self.fixed_height = fixed_height
        self.is_fingers_gesture_active = False
        self.dead_zone_enabled_for_detection = False
        self.dead_zone_anchor_point_fixed_x: Optional[int] = None
        self.dead_zone_anchor_point_dynamic_y: Optional[int] = None
        self.active_dead_zone_width = 0
        self.prev_index_tip_was_in_dead_zone = False
        self.current_dead_zone_bounds_for_drawing = None
    def _is_point_in_rect(self, px: int, py: int, rect_bounds: Tuple[int, int, int, int]) -> bool:
        left, top, right, bottom = rect_bounds
        return left <= px <= right and top <= py <= bottom
    def update(self, current_index_tip_x: int, current_index_tip_y: int, 
               fingers_gesture_currently_detected: bool,
               calculated_dynamic_width: int) -> Tuple[Optional[str], bool, Optional[Tuple[int, int, int, int]]]:
        exit_event: Optional[str] = None
        if fingers_gesture_currently_detected:
            if not self.is_fingers_gesture_active:
                self.is_fingers_gesture_active = True
                self.dead_zone_enabled_for_detection = True
                self.dead_zone_anchor_point_fixed_x = current_index_tip_x
                self.dead_zone_anchor_point_dynamic_y = current_index_tip_y
                self.active_dead_zone_width = calculated_dynamic_width 
                self.prev_index_tip_was_in_dead_zone = True 
            else:
                self.dead_zone_anchor_point_dynamic_y = current_index_tip_y
            if self.dead_zone_anchor_point_fixed_x is not None and self.dead_zone_anchor_point_dynamic_y is not None:
                center_x = self.dead_zone_anchor_point_fixed_x
                center_y = self.dead_zone_anchor_point_dynamic_y
                half_width = self.active_dead_zone_width / 2
                half_height = self.fixed_height / 2
                self.current_dead_zone_bounds_for_drawing = (
                    int(center_x - half_width), 
                    int(center_y - half_height), 
                    int(center_x + half_width), 
                    int(center_y + half_height)  
                )
            else:
                 self.current_dead_zone_bounds_for_drawing = None
        else:
            if self.is_fingers_gesture_active:
                self.is_fingers_gesture_active = False
                self.dead_zone_enabled_for_detection = False
                self.prev_index_tip_was_in_dead_zone = False
                self.dead_zone_anchor_point_fixed_x = None
                self.dead_zone_anchor_point_dynamic_y = None
                self.active_dead_zone_width = 0
                self.current_dead_zone_bounds_for_drawing = None
        if self.dead_zone_enabled_for_detection and self.current_dead_zone_bounds_for_drawing:
            is_current_tip_in_dead_zone = self._is_point_in_rect(
                current_index_tip_x, current_index_tip_y, self.current_dead_zone_bounds_for_drawing
            )
            if self.prev_index_tip_was_in_dead_zone and not is_current_tip_in_dead_zone:
                left_edge, _, right_edge, _ = self.current_dead_zone_bounds_for_drawing
                if current_index_tip_x < left_edge: exit_event = "left"
                elif current_index_tip_x > right_edge: exit_event = "right"
            self.prev_index_tip_was_in_dead_zone = is_current_tip_in_dead_zone
        draw_rect_info = None
        if self.dead_zone_enabled_for_detection and self.current_dead_zone_bounds_for_drawing:
            l, t, r, b = self.current_dead_zone_bounds_for_drawing
            draw_rect_info = (l, t, r - l, b - t)
        return exit_event, self.dead_zone_enabled_for_detection, draw_rect_info

current_song_id: Optional[str] = None; current_song_info: str = "Initializing..."
last_song_info_time: float = 0.0; spotify_lock: threading.Lock = threading.Lock()
spotify_state_lock: threading.Lock = threading.Lock()
choke_pause_activated_and_ignoring: bool = False; gesture_detected_message: str = ""
priority_gesture_message: str = ""; priority_message_set_time: float = 0.0
GESTURE_PRIORITY_MESSAGE_DURATION: float = 3.0
current_spotify_volume_percent: Optional[int] = None
volume_indicator_display_until: float = 0.0; VOLUME_INDICATOR_DURATION: float = 2.0
EMA_ALPHA_VOLUME: float = 0.5
mp_hands = mp.solutions.hands; mp_drawing = mp.solutions.drawing_utils
HAND_CONNECTION_ARRAY = np.array([(int(getattr(conn[0], 'value', conn[0])),
                                        int(getattr(conn[1], 'value', conn[1])))
                                       for conn in mp_hands.HAND_CONNECTIONS], dtype=np.int32)
HAND_CONNECTION_MAX_INDEX = int(HAND_CONNECTION_ARRAY.max(initial=0))
TARGET_GESTURE_FOR_SPOTIFY: str = "fingers"; GESTURE_CHOKE_FOR_PAUSE: str = "choke"
GESTURE_PEACE_FOR_PLAY: str = "peace"; GESTURE_VOLUME_CONTROL: str = "volume"
GESTURE_ESSA_FOR_LIKE: str = "essa" 
GESTURE_CONFIDENCE_THRESHOLD: float = 0.60
VOLUME_ROTATION_THRESHOLD_DEGREES: float = 3.0
VOLUME_CHANGE_AMOUNT_PERCENT: int = 10
VOLUME_ADJUSTMENT_COOLDOWN: float = 0.1
gesture_model: Optional[Any] = None; gesture_label_encoder: Optional[Any] = None
gesture_scaler: Optional[Any] = None
HandDataType = Dict[str, Any]
hand_data_defaults: HandDataType = {
    "dx_history": deque(maxlen=100), "last_gesture_time": 0.0, "dz_manager": None,
    "path_points": deque(maxlen=333), "path_last_time": 0.0, "angles": (0.0, 0.0, 0.0),
    "current_ml_gesture": "None", "current_ml_confidence": 0.0, "angle_z_history": deque(maxlen=5), 
    "smoothed_angle_z": 0.0, "volume_gesture_active": False, "volume_initial_raw_angle_z": 0.0, 
    "volume_last_smoothed_angle_z_for_delta_calc": 0.0, "volume_accumulated_rotation": 0.0, 
    "last_volume_adjustment_time": 0.0 
}
hand_data: Dict[str, HandDataType] = {"left": {}, "right": {}}
for hand_label_key in hand_data:
    hand_data[hand_label_key] = hand_data_defaults.copy()
    for k_deque in ["dx_history", "path_points", "angle_z_history"]:
        hand_data[hand_label_key][k_deque] = deque(maxlen=hand_data_defaults[k_deque].maxlen)
    hand_data[hand_label_key]["dz_manager"] = DeadZoneManager(fixed_height=60)
THEME_COLOR_PRIMARY_ACCENT = (0, 255, 255); THEME_COLOR_SECONDARY_ACCENT = (255, 165, 0)
THEME_COLOR_POSITIVE = (0, 255, 0); THEME_COLOR_NEGATIVE = (0, 0, 255)
THEME_COLOR_NEUTRAL_TEXT = (220, 220, 220); THEME_TEXT_BG_COLOR = (10, 10, 10)
THEME_COLOR_FPS = (255, 255, 0); THEME_HISTORY_BG = (20, 20, 30)
THEME_HISTORY_LINES = (100, 100, 255); THEME_VOLUME_BAR_FILL = (0, 150, 255)
THEME_VOLUME_BAR_BG = (50, 50, 50); PINKY_COLOR_BGR = (102, 51, 204)
LM_COLOR_LEFT = (0, 0, 255); LM_COLOR_RIGHT = (0, 255, 0); LM_COLOR_ACTIVE = (255, 255, 255)
DEADZONE_RECT_COLOR = THEME_COLOR_PRIMARY_ACCENT; DEADZONE_RECT_ALPHA = 0.3
DEADZONE_LABEL_COLOR = THEME_COLOR_NEUTRAL_TEXT
THEME_COLOR_LIKE_GESTURE = (255, 0, 255)
GESTURE_COOLDOWN: float = 0.5; PATH_DISPLAY_TIME: int = 10; DEADZONE_RECT_HEIGHT: int = 60
MIN_FINGER_DIST_FOR_DEADZONE_CALC: float = 5.0; MIN_DYNAMIC_DEADZONE_WIDTH: float = 20.0
DEADZONE_WIDTH_FACTOR: float = 10.0; DEADZONE_DISTANCE_REFERENCE_RATIO: float = 0.32
MIN_DEADZONE_DISTANCE_SCALE: float = 0.55; ML_GESTURE_TEXT_COLOR_BGR = THEME_COLOR_POSITIVE
MAX_FINGER_DIST_FOR_DEADZONE_DRAWING: float = 20.0; MAX_INITIAL_DEADZONE_WIDTH_PX: int = 100

def get_env_bool(key: str, default: bool) -> bool:
    val = os.getenv(key)
    if val is None: return default
    return val.lower() in ('true', '1', 't', 'y')

show_hand_landmarks: bool = get_env_bool("SHOW_HAND_LANDMARKS", True)
show_fps: bool = get_env_bool("SHOW_FPS", True)
show_pinky_path: bool = get_env_bool("SHOW_PINKY_PATH", False)
volume_gestures_enabled: bool = get_env_bool("VOLUME_GESTURES_ENABLED", False)
show_window_dimensions: bool = get_env_bool("SHOW_WINDOW_DIMENSIONS", False)
show_history_panel: bool = get_env_bool("SHOW_HISTORY_PANEL", False)
drawing_enabled: bool = get_env_bool("DRAWING_ENABLED", False)
show_deadzone_rect: bool = get_env_bool("SHOW_DEADZONE_RECT", True)
show_ml_gesture_debug: bool = get_env_bool("SHOW_ML_GESTURE_DEBUG", False)
enable_middle_finger_shutdown: bool = get_env_bool("ENABLE_MIDDLE_FINGER_SHUTDOWN", False)
show_mediapipe_mode_debug: bool = get_env_bool("SHOW_MEDIAPIPE_MODE_DEBUG", True)
_mediapipe_model_complexity: int = 1
try:
    env_mp_complexity = os.getenv("MEDIAPIPE_MODEL_COMPLEXITY")
    if env_mp_complexity is not None:
        _mediapipe_model_complexity = int(env_mp_complexity)
        if _mediapipe_model_complexity not in [0, 1]:
            print_warning(f"Invalid MEDIAPIPE_MODEL_COMPLEXITY value in .env: {env_mp_complexity}. Using 1.")
            _mediapipe_model_complexity = 1
except ValueError:
    print_warning(f" MEDIAPIPE_MODEL_COMPLEXITY is not a number in .env. Using 1.")
    _mediapipe_model_complexity = 1
_mediapipe_inference_downscale: float = 0.75
try:
    env_mp_downscale = os.getenv("MEDIAPIPE_INFERENCE_DOWNSCALE")
    if env_mp_downscale is not None:
        _mediapipe_inference_downscale = float(env_mp_downscale)
    if not (0.1 <= _mediapipe_inference_downscale <= 1.0):
        print_warning(
            f"Invalid MEDIAPIPE_INFERENCE_DOWNSCALE value in .env: {_mediapipe_inference_downscale}. Using 0.75."
        )
        _mediapipe_inference_downscale = 0.75
except ValueError:
    print_warning(" MEDIAPIPE_INFERENCE_DOWNSCALE is not a number in .env. Using 0.75.")
    _mediapipe_inference_downscale = 0.75
_mediapipe_reinit_pending: bool = False
_mediapipe_config_lock = threading.Lock()
spotify_command_queue = queue.Queue(maxsize=32)
spotify_worker_thread: Optional[threading.Thread] = None
stop_event = threading.Event()
SPOTIFY_STATE_TTL: float = 1.0
SPOTIFY_REFRESH_RETRY_DELAY: float = 0.5
SPOTIFY_POST_ACTION_REFRESH_DELAYS: Dict[str, float] = {"pause": 0.5, "play": 0.5, "next": 0.8, "prev": 0.8}
UI_UPDATE_INTERVAL_MS: int = 16
spotify_state_cache: Dict[str, Any] = {
    "playback": None,
    "is_playing": False,
    "has_device": False,
    "song_id": None,
    "song_info": current_song_info,
    "volume_percent": None,
    "last_fetch": 0.0,
    "last_error": None,
    "refresh_pending": False
}

T_LatestValue = TypeVar("T_LatestValue")

class LatestValueSlot(Generic[T_LatestValue]):
    def __init__(self):
        self._lock = threading.Lock()
        self._value: Optional[T_LatestValue] = None
        self._version: int = 0

    def write(self, value: T_LatestValue) -> int:
        with self._lock:
            self._value = value
            self._version += 1
            return self._version

    def read_if_newer(self, last_seen_version: int) -> Tuple[Optional[T_LatestValue], int]:
        with self._lock:
            if self._version == last_seen_version:
                return None, self._version
            return self._value, self._version

raw_frame_slot: LatestValueSlot[Tuple[np.ndarray, Tuple[int, int]]] = LatestValueSlot()
processed_data_slot: LatestValueSlot[Tuple[np.ndarray, List[Dict[str, Any]]]] = LatestValueSlot()

def toggle_and_save_bool_flag(key: str, current_value: bool, display_name: str) -> bool:
    new_value = not current_value
    try:
        set_key(dotenv_path, key, 'True' if new_value else 'False', quote_mode='never', export=False)
        print_success(f"{display_name} saved to .env: {'ENABLED' if new_value else 'DISABLED'}")
    except Exception as e:
        print_error(f"Failed to save {display_name} to .env: {e}")
    return new_value

def get_cached_spotify_snapshot() -> Dict[str, Any]:
    with spotify_state_lock:
        return {
            "playback": spotify_state_cache["playback"],
            "is_playing": spotify_state_cache["is_playing"],
            "has_device": spotify_state_cache["has_device"],
            "song_id": spotify_state_cache["song_id"],
            "song_info": spotify_state_cache["song_info"],
            "volume_percent": spotify_state_cache["volume_percent"],
            "last_fetch": spotify_state_cache["last_fetch"],
            "refresh_pending": spotify_state_cache["refresh_pending"],
            "last_error": spotify_state_cache["last_error"]
        }

def _set_spotify_cache_refresh_pending(is_pending: bool) -> None:
    with spotify_state_lock:
        spotify_state_cache["refresh_pending"] = is_pending

def _sleep_with_stop(delay_seconds: float) -> None:
    deadline = time.perf_counter() + delay_seconds
    while not stop_event.is_set():
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        time.sleep(min(0.05, remaining))

def _update_cached_spotify_state(playback: Optional[Dict[str, Any]], fetch_time: float) -> None:
    global current_song_id, current_song_info, choke_pause_activated_and_ignoring, current_spotify_volume_percent
    was_ignoring_choke_before_update = choke_pause_activated_and_ignoring
    is_now_playing = False
    has_device = False
    new_song_info = current_song_info
    new_song_id = current_song_id
    new_volume_percent = current_spotify_volume_percent

    if playback:
        device = playback.get('device')
        has_device = bool(device)
        if device and device.get('volume_percent') is not None and fetch_time > volume_indicator_display_until:
            new_volume_percent = device['volume_percent']

        item = playback.get('item')
        is_now_playing = playback.get('is_playing', False)
        if item:
            is_temporary_status_message = any(sub in current_song_info for sub in ["Paused/Stopped", "Playing...", "No active device", "Error"])
            if item.get('id') != current_song_id or \
               (is_now_playing and (is_temporary_status_message or fetch_time <= volume_indicator_display_until)):
                new_song_id = item['id']
                artist = item.get('artists', [{}])[0].get('name', 'Unknown Artist')
                title = item.get('name', 'Unknown Title')
                full_info = f"Now playing: {artist} - {title}"
                new_song_info = unicodedata.normalize('NFKD', full_info).encode('ASCII', 'ignore').decode('ASCII', 'ignore')
            elif not is_now_playing:
                if fetch_time > volume_indicator_display_until and not any(sub in new_song_info for sub in ["Paused/Stopped"]):
                    new_song_info = "Paused / Stopped"
                if current_song_id is not None and fetch_time > volume_indicator_display_until:
                    new_song_id = None
        elif not is_now_playing and device:
            if fetch_time > volume_indicator_display_until and not any(sub in new_song_info for sub in ["Paused/Stopped"]):
                new_song_info = "Paused / Stopped"
            new_song_id = None
    else:
        new_song_info = "No active Spotify device found."
        new_song_id = None
        new_volume_percent = None

    current_song_id = new_song_id
    current_song_info = new_song_info
    current_spotify_volume_percent = new_volume_percent

    if was_ignoring_choke_before_update and is_now_playing:
        print_info(" Playback resumed. Re-enabling 'choke' detection.")
        choke_pause_activated_and_ignoring = False

    with spotify_state_lock:
        spotify_state_cache.update({
            "playback": playback,
            "is_playing": is_now_playing,
            "has_device": has_device,
            "song_id": current_song_id,
            "song_info": current_song_info,
            "volume_percent": current_spotify_volume_percent,
            "last_fetch": fetch_time,
            "last_error": None,
            "refresh_pending": False
        })

def _set_spotify_error_state(message: str, error_label: str) -> None:
    global current_song_info
    current_song_info = message
    with spotify_state_lock:
        spotify_state_cache.update({
            "playback": None,
            "is_playing": False,
            "has_device": False,
            "song_id": current_song_id,
            "song_info": current_song_info,
            "last_error": error_label,
            "refresh_pending": False
        })

def _refresh_spotify_state_from_api() -> None:
    global sp, last_song_info_time
    if sp is None:
        _set_spotify_error_state("Spotify client not initialized.", "not_initialized")
        return
    fetch_time = time.perf_counter()
    try:
        with spotify_lock:
            playback = sp.current_playback()
        _update_cached_spotify_state(playback, fetch_time)
        last_song_info_time = fetch_time
    except spotipy.exceptions.SpotifyException as e:
        print_error(f" Spotify API error in update_current_song_info: {e}.")
        if e.http_status == 401:
            _set_spotify_error_state(" Spotify authorization error - re-authenticate.", f"spotify_{e.http_status}")
        else:
            _set_spotify_error_state(" Error fetching info.", f"spotify_{e.http_status}")
    except Exception as e:
        print_error(f" Error updating song info: {e}")
        _set_spotify_error_state(" Error fetching info.", "generic_fetch_error")

def enqueue_spotify_refresh(force: bool = False) -> None:
    global last_song_info_time
    now = time.perf_counter()
    with spotify_state_lock:
        refresh_pending = spotify_state_cache["refresh_pending"]
        last_fetch = spotify_state_cache["last_fetch"]
        if refresh_pending:
            return
        if not force and now - last_fetch < SPOTIFY_STATE_TTL:
            return
        spotify_state_cache["refresh_pending"] = True
    try:
        spotify_command_queue.put_nowait({"type": "refresh", "force": force})
        last_song_info_time = now
    except queue.Full:
        _set_spotify_cache_refresh_pending(False)
        print_warning(" Spotify refresh queue is full. Skipping refresh request.")

def update_current_song_info() -> None:
    enqueue_spotify_refresh(force=True)

def maybe_update_current_song_info() -> None:
    enqueue_spotify_refresh(force=False)

def set_priority_message(message: str):
    global priority_gesture_message, priority_message_set_time
    priority_gesture_message = message
    priority_message_set_time = time.perf_counter()

def _spotify_control_worker(direction: str = "next") -> None:
    global sp, choke_pause_activated_and_ignoring
    if sp is None:
        print_warning(" Spotify client not initialized, cannot control playback.")
        return
    temp_message_for_gesture = ""
    action_taken = False
    try:
        with spotify_lock:
            assert sp is not None
            current_playback_state = sp.current_playback()
            if direction == "play":
                if current_playback_state and current_playback_state.get('is_playing', False):
                    print_info(" Spotify already playing for 'play' command.")
                else:
                    sp.start_playback()
                    action_taken = True
                    if choke_pause_activated_and_ignoring:
                        print_info(" 'Choke' gesture re-enabled after playback resumed.")
                        choke_pause_activated_and_ignoring = False
            elif not current_playback_state or not current_playback_state.get('device'):
                print_warning(" Spotify control failed: No active device.")
                temp_message_for_gesture = "Error: No active Spotify device"
            else:
                if direction == "next": temp_message_for_gesture = " Loading next track!"; sp.next_track(); action_taken = True
                elif direction == "prev": temp_message_for_gesture = " Loading previous track!"; sp.previous_track(); action_taken = True
                elif direction == "pause":
                    if current_playback_state.get('is_playing', False): sp.pause_playback(); action_taken = True
                    else: print_info(" Spotify already paused or no playback to pause.")
                if action_taken and direction in ["next", "prev"] and choke_pause_activated_and_ignoring:
                    print_info(f" 'Choke' gesture re-enabled after {direction} track change.")
                    choke_pause_activated_and_ignoring = False
        if temp_message_for_gesture:
            set_priority_message(temp_message_for_gesture)
        if action_taken:
            _sleep_with_stop(SPOTIFY_POST_ACTION_REFRESH_DELAYS.get(direction, SPOTIFY_REFRESH_RETRY_DELAY))
            _refresh_spotify_state_from_api()
    except spotipy.exceptions.SpotifyException as e:
        print_error(f" Spotify API error during control ({direction}): {e}.")
        error_msg = f"Spotify Error: {e.http_status}"
        set_priority_message(error_msg)
        if e.http_status in [403, 404]:
            _sleep_with_stop(SPOTIFY_REFRESH_RETRY_DELAY)
            _refresh_spotify_state_from_api()
        elif e.http_status == 401:
            set_priority_message(" Spotify authorization error - re-authenticate!")
    except Exception as e:
        print_error(f" Error in spotify_control ({direction}): {e}.")
        set_priority_message("Control Error")

def spotify_control(direction: str = "next") -> None:
    global sp
    if sp is None:
        print_warning(" Spotify client not initialized, cannot control playback.")
        return
    try:
        spotify_command_queue.put_nowait({"type": "control", "direction": direction})
    except queue.Full:
        print_warning(f" Spotify command queue is full. Dropping control command: {direction}.")

def spotify_volume_control(change_direction: str) -> None:
    global sp
    if sp is None:
        print_warning(" Spotify client not initialized, cannot control volume.")
        return
    try:
        spotify_command_queue.put_nowait({"type": "volume", "direction": change_direction})
    except queue.Full:
        print_warning(f" Spotify command queue is full. Dropping volume command: {change_direction}.")

def _spotify_volume_control_worker(change_direction: str) -> None:
    global sp, current_spotify_volume_percent, volume_indicator_display_until
    temp_volume_message = ""
    try:
        with spotify_lock:
            assert sp is not None
            playback = sp.current_playback()
            if not playback or not playback.get('device') or playback['device'].get('volume_percent') is None:
                print_warning(" Spotify volume control failed: No active device or volume info.")
                set_priority_message("Error: No device for volume")
                return
            current_volume_api = playback['device']['volume_percent']
            new_volume = current_volume_api
            if change_direction == "up": new_volume = min(100, current_volume_api + VOLUME_CHANGE_AMOUNT_PERCENT)
            elif change_direction == "down": new_volume = max(0, current_volume_api - VOLUME_CHANGE_AMOUNT_PERCENT)
            else: return
            if new_volume != current_volume_api:
                sp.volume(new_volume)
                current_spotify_volume_percent = new_volume
                volume_indicator_display_until = time.perf_counter() + VOLUME_INDICATOR_DURATION
                with spotify_state_lock:
                    spotify_state_cache["volume_percent"] = new_volume
                print_info(f" Spotify volume set to {new_volume}% (was {current_volume_api}%)")
                temp_volume_message = f"Volume {'UP' if change_direction == 'up' else 'DOWN'}: {new_volume}%"
            else:
                current_spotify_volume_percent = new_volume
                volume_indicator_display_until = time.perf_counter() + VOLUME_INDICATOR_DURATION
                with spotify_state_lock:
                    spotify_state_cache["volume_percent"] = new_volume
                temp_volume_message = f"Volume Max/Min: {new_volume}%"
                print_info(f" Spotify volume already at {'max' if new_volume == 100 else 'min'}.")
        if temp_volume_message:
            set_priority_message(temp_volume_message)
        _sleep_with_stop(SPOTIFY_REFRESH_RETRY_DELAY)
        _refresh_spotify_state_from_api()
    except spotipy.exceptions.SpotifyException as e:
        print_error(f" Spotify API error during volume control ({change_direction}): {e}.")
        set_priority_message(f"Spotify Vol Error: {e.http_status}")
        if e.http_status in [403, 404]:
            _sleep_with_stop(SPOTIFY_REFRESH_RETRY_DELAY)
            _refresh_spotify_state_from_api()
        elif e.http_status == 401:
            set_priority_message(" Spotify authorization error - re-authenticate!")
    except Exception as e:
        print_error(f" Error in spotify_volume_control ({change_direction}): {e}")
        set_priority_message(" Volume control error.")

def spotify_add_current_track_to_liked() -> None:
    global sp, current_song_id
    if sp is None:
        print_warning(" Spotify client not initialized, cannot add track to liked songs.")
        set_priority_message("Error: Spotify not connected.")
        return
    try:
        spotify_command_queue.put_nowait({"type": "like"})
    except queue.Full:
        print_warning(" Spotify command queue is full. Dropping like-track command.")

def _spotify_like_track_worker() -> None:
    global sp, current_song_id
    message_to_display = ""
    with spotify_state_lock:
        track_id_to_like = spotify_state_cache["song_id"] or current_song_id
    if not track_id_to_like:
        message_to_display = "ESSA! (Nothing playing)"
        print_info(" Like track: No current song ID. Must play something first!")
        set_priority_message(message_to_display)
        return
    try:
        with spotify_lock:
            assert sp is not None
            results = sp.current_user_saved_tracks_contains(tracks=[track_id_to_like])
            if results and results[0]:
                message_to_display = "ESSA! (Already liked!)"
                print_info(f" Track {track_id_to_like} is already in liked songs.")
            else:
                sp.current_user_saved_tracks_add(tracks=[track_id_to_like])
                message_to_display = "ESSA! Track liked!"
                print_success(f" Track {track_id_to_like} added to liked songs.")
    except spotipy.exceptions.SpotifyException as e:
        print_error(f" Spotify API error liking track {track_id_to_like}: {e}.")
        message_to_display = f"ESSA! (Like Error: {e.http_status})"
        if e.http_status == 401:
            message_to_display = " Spotify authorization error - re-authenticate."
    except Exception as e:
        print_error(f" Error in spotify_add_current_track_to_liked for track {track_id_to_like}: {e}")
        message_to_display = "ESSA! (Like error)"
    if message_to_display:
        set_priority_message(message_to_display)

def spotify_worker_loop() -> None:
    print_info(" Spotify worker started.")
    while not stop_event.is_set():
        try:
            command = spotify_command_queue.get(timeout=0.1)
        except queue.Empty:
            continue
        try:
            command_type = command.get("type")
            if command_type == "refresh":
                _refresh_spotify_state_from_api()
            elif command_type == "control":
                _spotify_control_worker(command.get("direction", "next"))
            elif command_type == "volume":
                _spotify_volume_control_worker(command.get("direction", "up"))
            elif command_type == "like":
                _spotify_like_track_worker()
        finally:
            if command.get("type") == "refresh":
                _set_spotify_cache_refresh_pending(False)
    print_info(" Spotify worker finished.")

def load_gesture_model() -> bool:
    global gesture_model, gesture_label_encoder, gesture_scaler
    try:
        if not all(os.path.exists(p) for p in [MODEL_PATH, LABEL_ENCODER_PATH, SCALER_PATH]):
            print_error(" Model, encoder or scaler files are missing!")
            print_error(f"       Expected paths:\n       Model: {MODEL_PATH} (exists: {os.path.exists(MODEL_PATH)})\n       Label Encoder: {LABEL_ENCODER_PATH} (exists: {os.path.exists(LABEL_ENCODER_PATH)})\n       Scaler: {SCALER_PATH} (exists: {os.path.exists(SCALER_PATH)})")
            return False
        gesture_model = joblib.load(MODEL_PATH)
        gesture_label_encoder = joblib.load(LABEL_ENCODER_PATH)
        gesture_scaler = joblib.load(SCALER_PATH)
        print_success(" Gesture recognition model loaded successfully.")
        if gesture_label_encoder is not None and hasattr(gesture_label_encoder, 'classes_'):
             print_info(f" Recognizing these gestures: {gesture_label_encoder.classes_}")
             for gest_const, name in [(TARGET_GESTURE_FOR_SPOTIFY, "Target"), 
                                      (GESTURE_CHOKE_FOR_PAUSE, "Pause"), 
                                      (GESTURE_PEACE_FOR_PLAY, "Play"), 
                                      (GESTURE_VOLUME_CONTROL, "Volume"),
                                      (GESTURE_ESSA_FOR_LIKE, "Like")]:
                 if gest_const not in gesture_label_encoder.classes_:
                     print_warning(f" Gesture {name} ('{gest_const}') is not among model classes. Was it not trained?")
        return True
    except Exception as e:
        print_error(f" Error loading gesture model: {e}.")
        return False

NormalizedLandmarkType = Any

def normalize_landmarks_ml(landmarks_image: List[NormalizedLandmarkType], out_buffer: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
    if not landmarks_image or len(landmarks_image) < 21:
        return None
    base_x, base_y = landmarks_image[0].x, landmarks_image[0].y
    scale: float = 1.0
    if len(landmarks_image) > mp.solutions.hands.HandLandmark.MIDDLE_FINGER_MCP:
        wrist_lm = landmarks_image[mp.solutions.hands.HandLandmark.WRIST]
        middle_mcp_lm = landmarks_image[mp.solutions.hands.HandLandmark.MIDDLE_FINGER_MCP]
        calculated_scale = math.hypot(middle_mcp_lm.x - wrist_lm.x, middle_mcp_lm.y - wrist_lm.y)
        if calculated_scale > 1e-6:
            scale = calculated_scale
    expected_feature_count = len(landmarks_image) * 2
    if out_buffer is None or out_buffer.shape[0] != expected_feature_count:
        out_buffer = np.empty(expected_feature_count, dtype=np.float32)
    buffer_idx = 0
    inv_scale = 1.0 / scale
    for landmark in landmarks_image:
        out_buffer[buffer_idx] = (landmark.x - base_x) * inv_scale
        out_buffer[buffer_idx + 1] = (landmark.y - base_y) * inv_scale
        buffer_idx += 2
    return out_buffer

def swap_hand_label(label: str) -> str:
    if label == "left":
        return "right"
    if label == "right":
        return "left"
    return label

def get_deadzone_distance_scale(hand_size_px: float, frame_w: int, frame_h: int) -> float:
    reference_hand_size_px = min(frame_w, frame_h) * DEADZONE_DISTANCE_REFERENCE_RATIO
    if reference_hand_size_px <= 1e-6:
        return 1.0
    raw_scale = hand_size_px / reference_hand_size_px
    return max(MIN_DEADZONE_DISTANCE_SCALE, min(raw_scale, 1.0))

def get_hand_rotation_angles(landmarks: List[NormalizedLandmarkType]) -> Tuple[float, float, float]:
    try:
        required_indices = [mp_hands.HandLandmark.WRIST, mp_hands.HandLandmark.INDEX_FINGER_MCP, mp_hands.HandLandmark.MIDDLE_FINGER_MCP]
        if not all(idx < len(landmarks) for idx in required_indices): return 0.0, 0.0, 0.0
        wrist_lm = landmarks[mp_hands.HandLandmark.WRIST]
        index_mcp_lm = landmarks[mp_hands.HandLandmark.INDEX_FINGER_MCP]
        middle_mcp_lm = landmarks[mp_hands.HandLandmark.MIDDLE_FINGER_MCP]
        wrist = np.array([wrist_lm.x, wrist_lm.y, wrist_lm.z])
        index_mcp = np.array([index_mcp_lm.x, index_mcp_lm.y, index_mcp_lm.z])
        middle_mcp = np.array([middle_mcp_lm.x, middle_mcp_lm.y, middle_mcp_lm.z])
        v1 = index_mcp - wrist; v2 = middle_mcp - wrist
        normal = np.cross(v1, v2); norm_magnitude = np.linalg.norm(normal)
        if norm_magnitude < 1e-6: return 0.0, 0.0, 0.0
        normal_unit = normal / norm_magnitude
        angle_x_rot = math.degrees(math.atan2(normal_unit[1], normal_unit[2]))
        angle_y_rot = math.degrees(math.atan2(normal_unit[2], normal_unit[0]))
        angle_z_rot = math.degrees(math.atan2(normal_unit[1], normal_unit[0]))
        return angle_x_rot, angle_y_rot, angle_z_rot
    except Exception: return 0.0, 0.0, 0.0

def is_hand_facing_camera(hand_label: str, raw_angle_y: float) -> bool:
    if hand_label == "right":
        return -130 < raw_angle_y < -50
    if hand_label == "left":
        return 50 < raw_angle_y < 130
    return False

def _is_landmark_vertical(tip: Optional[NormalizedLandmarkType], mcp: Optional[NormalizedLandmarkType], tolerance_ratio: float, vertical_threshold: float) -> bool:
    if tip is None or mcp is None:
        return False
    dy = mcp.y - tip.y
    dx = abs(tip.x - mcp.x)
    return dy > vertical_threshold and (dx / dy < tolerance_ratio if dy > 1e-6 else True)

def analyze_hand_landmarks(landmarks: List[NormalizedLandmarkType], points_px: np.ndarray, vertical_tolerance_ratio: float = 0.6, vertical_threshold: float = 0.01) -> Dict[str, Any]:
    def get_landmark(idx: int) -> Optional[NormalizedLandmarkType]:
        return landmarks[idx] if idx < len(landmarks) else None

    def finger_up(tip_idx: int, pip_idx: int) -> bool:
        tip = get_landmark(tip_idx)
        pip = get_landmark(pip_idx)
        return bool(tip and pip and tip.y < pip.y)

    index_tip_idx = mp_hands.HandLandmark.INDEX_FINGER_TIP
    index_pip_idx = mp_hands.HandLandmark.INDEX_FINGER_PIP
    index_mcp_idx = mp_hands.HandLandmark.INDEX_FINGER_MCP
    middle_tip_idx = mp_hands.HandLandmark.MIDDLE_FINGER_TIP
    middle_pip_idx = mp_hands.HandLandmark.MIDDLE_FINGER_PIP
    middle_mcp_idx = mp_hands.HandLandmark.MIDDLE_FINGER_MCP
    ring_tip_idx = mp_hands.HandLandmark.RING_FINGER_TIP
    ring_pip_idx = mp_hands.HandLandmark.RING_FINGER_PIP
    pinky_tip_idx = mp_hands.HandLandmark.PINKY_TIP
    pinky_pip_idx = mp_hands.HandLandmark.PINKY_PIP
    wrist_idx = mp_hands.HandLandmark.WRIST

    index_tip = get_landmark(index_tip_idx)
    index_mcp = get_landmark(index_mcp_idx)
    middle_tip = get_landmark(middle_tip_idx)
    middle_mcp = get_landmark(middle_mcp_idx)
    pinky_tip = get_landmark(pinky_tip_idx)

    index_up = finger_up(index_tip_idx, index_pip_idx)
    middle_up = finger_up(middle_tip_idx, middle_pip_idx)
    ring_up = finger_up(ring_tip_idx, ring_pip_idx)
    pinky_up = finger_up(pinky_tip_idx, pinky_pip_idx)

    index_vertical = _is_landmark_vertical(index_tip, index_mcp, vertical_tolerance_ratio, vertical_threshold)
    middle_vertical = _is_landmark_vertical(middle_tip, middle_mcp, vertical_tolerance_ratio, vertical_threshold)

    return {
        "index_up": index_up,
        "middle_up": middle_up,
        "ring_up": ring_up,
        "pinky_up": pinky_up,
        "fingers_vertical_check": index_vertical and middle_vertical,
        "middle_finger_vertical_check": middle_vertical,
        "current_x_tip": int(points_px[index_tip_idx][0]) if points_px.shape[0] > index_tip_idx else 0,
        "current_y_tip": int(points_px[index_tip_idx][1]) if points_px.shape[0] > index_tip_idx else 0,
        "wrist_x_for_history": int(points_px[wrist_idx][0]) if points_px.shape[0] > wrist_idx else 0,
        "pinky_tip_point": (
            int(points_px[pinky_tip_idx][0]),
            int(points_px[pinky_tip_idx][1])
        ) if points_px.shape[0] > pinky_tip_idx else None,
        "pinky_tip_z": pinky_tip.z if pinky_tip is not None else 0.0
    }

def extract_hand_processing_data(
    landmarks: List[NormalizedLandmarkType],
    frame_w: int,
    frame_h: int,
    vertical_tolerance_ratio: float = 0.6,
    vertical_threshold: float = 0.01
) -> Dict[str, Any]:
    if not landmarks:
        empty_points = np.empty((0, 2), dtype=np.float32)
        return {
            "points_px": empty_points,
            "hand_size_px": 0.0,
            "finger_distance_px": 0.0,
            "index_up": False,
            "middle_up": False,
            "ring_up": False,
            "pinky_up": False,
            "fingers_vertical_check": False,
            "middle_finger_vertical_check": False,
            "current_x_tip": 0,
            "current_y_tip": 0,
            "wrist_x_for_history": 0,
            "pinky_tip_point": None,
            "pinky_tip_z": 0.0
        }

    points_px = np.empty((len(landmarks), 2), dtype=np.float32)
    min_x = float('inf'); min_y = float('inf')
    max_x = float('-inf'); max_y = float('-inf')
    for idx, landmark in enumerate(landmarks):
        raw_x = landmark.x * frame_w
        raw_y = landmark.y * frame_h
        if raw_x < min_x: min_x = raw_x
        if raw_y < min_y: min_y = raw_y
        if raw_x > max_x: max_x = raw_x
        if raw_y > max_y: max_y = raw_y
        points_px[idx, 0] = frame_w - raw_x
        points_px[idx, 1] = raw_y

    index_tip_idx = mp_hands.HandLandmark.INDEX_FINGER_TIP
    middle_tip_idx = mp_hands.HandLandmark.MIDDLE_FINGER_TIP
    finger_distance_px = 0.0
    if points_px.shape[0] > max(index_tip_idx, middle_tip_idx):
        index_tip_raw_x = frame_w - points_px[index_tip_idx][0]
        index_tip_raw_y = points_px[index_tip_idx][1]
        middle_tip_raw_x = frame_w - points_px[middle_tip_idx][0]
        middle_tip_raw_y = points_px[middle_tip_idx][1]
        finger_distance_px = math.hypot(middle_tip_raw_x - index_tip_raw_x, middle_tip_raw_y - index_tip_raw_y)

    hand_posture_info = analyze_hand_landmarks(landmarks, points_px, vertical_tolerance_ratio, vertical_threshold)
    hand_posture_info.update({
        "points_px": points_px,
        "hand_size_px": math.hypot(max_x - min_x, max_y - min_y),
        "finger_distance_px": float(finger_distance_px)
    })
    return hand_posture_info

def reset_pinky_paths() -> None:
    global hand_data
    for hand_label in hand_data: hand_data[hand_label]["path_points"].clear()

HUD_FONT_CACHE: Dict[int, QFont] = {}
HUD_TEXT_METRICS_CACHE: Dict[Tuple[str, int], Tuple[int, int, int]] = {}
HUD_TEXT_LAYOUT_CACHE: Dict[Tuple[str, int, Tuple[int, int, int], Tuple[int, int, int], int], Tuple[Any, ...]] = {}

def bgr_to_qcolor(color: Tuple[int, int, int]) -> QColor:
    return QColor(color[2], color[1], color[0])

def get_hud_font(pixel_size: int) -> QFont:
    pixel_size = max(1, pixel_size)
    cached_font = HUD_FONT_CACHE.get(pixel_size)
    if cached_font is None:
        cached_font = QFont("Sans Serif")
        cached_font.setPixelSize(pixel_size)
        HUD_FONT_CACHE[pixel_size] = cached_font
    return cached_font

def get_hud_text_metrics(text: str, pixel_size: int) -> Tuple[int, int, int]:
    cache_key = (text, pixel_size)
    cached_metrics = HUD_TEXT_METRICS_CACHE.get(cache_key)
    if cached_metrics is None:
        if len(HUD_TEXT_METRICS_CACHE) >= 512:
            HUD_TEXT_METRICS_CACHE.clear()
        metrics = QFontMetricsF(get_hud_font(pixel_size))
        cached_metrics = (
            int(math.ceil(metrics.horizontalAdvance(text))),
            int(math.ceil(metrics.height())),
            int(math.ceil(metrics.ascent()))
        )
        HUD_TEXT_METRICS_CACHE[cache_key] = cached_metrics
    return cached_metrics

def get_hud_text_layout(
    text: str,
    pos: Tuple[int, int],
    text_color: Tuple[int, int, int],
    pixel_size: int,
    bg_color: Tuple[int, int, int],
    padding: int = 5
) -> Tuple[Any, ...]:
    cache_key = (text, pixel_size, text_color, bg_color, padding)
    cached_layout = HUD_TEXT_LAYOUT_CACHE.get(cache_key)
    if cached_layout is None:
        if len(HUD_TEXT_LAYOUT_CACHE) >= 512:
            HUD_TEXT_LAYOUT_CACHE.clear()
        text_w, text_h, text_ascent = get_hud_text_metrics(text, pixel_size)
        cached_layout = (text, 0, 0, text_color, pixel_size, bg_color, padding, text_w, text_h, text_ascent)
        HUD_TEXT_LAYOUT_CACHE[cache_key] = cached_layout
    return (
        cached_layout[0], pos[0], pos[1], cached_layout[3], cached_layout[4],
        cached_layout[5], cached_layout[6], cached_layout[7], cached_layout[8], cached_layout[9]
    )

def queue_hud_text(draw_data: Dict[str, Any], text: str, pos: Tuple[int, int], text_color: Tuple[int, int, int], pixel_size: int, bg_color: Tuple[int, int, int], padding: int = 5) -> int:
    layout = get_hud_text_layout(text, pos, text_color, pixel_size, bg_color, padding)
    draw_data['texts'].append(layout)
    return layout[8] + 2 * padding

def prune_expired_path_points(path_points: Deque[Tuple[int, int, float, float]], current_time: float, max_age: float) -> None:
    while path_points and current_time - path_points[0][3] >= max_age:
        path_points.popleft()

def test_camera_reader_source(source_index: int, width: int, height: int, fps_req: int) -> bool:
    cam_test: Optional[CameraReader] = None
    try:
        ## OPTIMIZATION: Use the aliased 'sys_platform' to prevent conflicts.
        backend: Optional[int] = cv2.CAP_DSHOW if sys_platform.system() == "Windows" else None
        print_status(f"   Testing camera index {source_index} with backend: {'DSHOW' if backend == cv2.CAP_DSHOW else 'Default'}.")
        cam_test = CameraReader(src=source_index, width=width, height=height, fps=fps_req, backend=backend).start()
        time.sleep(0.5)
        frame = cam_test.read()
        if frame is not None and frame.shape[0] > 0 and frame.shape[1] > 0:
            print_info(f" Successfully opened and read frame from camera index {source_index} (Resolution: {frame.shape[1]}x{frame.shape[0]}).")
            return True
        else: print_warning(f" Failed to read frame from camera index {source_index} or frame is corrupted."); return False
    except Exception as e: print_error(f" Error while testing camera index {source_index}: {e}."); return False
    finally:
        if cam_test: cam_test.stop()

def get_camera_index_interactive(max_indices_to_check: int = 5, test_w: int = 640, test_h: int = 360,
                                 test_fps: int = 60, force_scan: bool = False) -> int:
    global dotenv_path
    load_dotenv(dotenv_path=dotenv_path, override=True) 
    default_cam_env: Optional[str] = os.getenv("DEFAULT_CAM", "0")
    if default_cam_env and not force_scan:
        try:
            cam_index = int(default_cam_env)
            print_info(f" Found DEFAULT_CAM={cam_index} in .env. Attempting to use it.")
            if test_camera_reader_source(cam_index, test_w, test_h, test_fps):
                print_success(f" Saved camera (index {cam_index}) works correctly."); return cam_index
            else:
                print_warning(f" Saved camera (index {cam_index}) failed the test. Scanning again.")
                if os.path.exists(dotenv_path): unset_key(dotenv_path, "DEFAULT_CAM")
        except ValueError:
            print_warning(f" Invalid DEFAULT_CAM value ('{default_cam_env}') in .env. Scanning.")
            if os.path.exists(dotenv_path): unset_key(dotenv_path, "DEFAULT_CAM")
    print_header(f"{'Forced ' if force_scan else ''}Scanning for available cameras (CameraReader attempts)")
    available_cameras_info: List[Tuple[int, str]] = []
    for i in range(max_indices_to_check):
        if test_camera_reader_source(i, test_w, test_h, test_fps):
            available_cameras_info.append((i, f"Camera (System Index {i})"))
    if not available_cameras_info:
        exit_with_message(" No camera works. Exiting.", level="CRITICAL")
    selected_cam_index: int = -1
    if len(available_cameras_info) == 1:
        selected_cam_index = available_cameras_info[0][0]
        print_info(f" Found only one working camera ({available_cameras_info[0][1]}). Selecting it automatically.")
    else:
        print_header("Available Cameras")
        for idx, (cam_idx_val, display_name) in enumerate(available_cameras_info): print(f"{ConsoleColors.OKGREEN}{idx + 1}. {display_name}{ConsoleColors.ENDC}")
        while True:
            try:
                choice_str = input(f"{ConsoleColors.OKBLUE} Select camera (1-{len(available_cameras_info)}) or 'q' to quit: {ConsoleColors.ENDC}")
                if choice_str.lower() == 'q':
                    print_info(" User canceled camera selection.")
                    exit_with_message(" Camera selection canceled.", 0, level="INFO")
                choice_num = int(choice_str)
                if 1 <= choice_num <= len(available_cameras_info):
                    selected_cam_index = available_cameras_info[choice_num - 1][0]
                    print_success(f" Selected camera: {available_cameras_info[choice_num - 1][1]}"); break
                else: print_warning(f" Invalid choice. Please enter a number from 1 to {len(available_cameras_info)}.")
            except ValueError: print_warning(" Invalid input. Please enter a number.")
            except Exception as e:
                exit_with_message(f" Error during selection: {e}. Exiting.", level="CRITICAL")
    if not os.path.exists(dotenv_path):
        print_info(f" Creating .env file at: {dotenv_path}")
        try:
            with open(dotenv_path, 'w') as f: pass
        except IOError as e: print_error(f" Failed to create .env file: {e}. Camera selection not saved."); return selected_cam_index
    try:
        set_key(dotenv_path, "DEFAULT_CAM", str(selected_cam_index), quote_mode="never", export=False)
        print_success(f" Saved DEFAULT_CAM={selected_cam_index} to {dotenv_path}.")
    except Exception as e: print_error(f" Failed to save DEFAULT_CAM to .env: {e}. Camera selection not saved.")
    return selected_cam_index

def set_windows_high_priority():
    ## OPTIMIZATION: Use the aliased 'sys_platform' to prevent conflicts.
    if sys_platform.system() == "Windows":
        try:
            pid = os.getpid()
            p = psutil.Process(pid)
            current_priority = p.nice()
            print_info(f" Current process priority (PID {pid}) on Windows: {current_priority}.")
            target_priority_rt = psutil.REALTIME_PRIORITY_CLASS
            target_priority_high = psutil.HIGH_PRIORITY_CLASS
            if current_priority != target_priority_rt:
                try:
                    print_info(f" Attempting to set process priority to REALTIME ({target_priority_rt}). Requires admin privileges, may fail.")
                    p.nice(target_priority_rt)
                    new_priority = p.nice()
                    if new_priority == target_priority_rt:
                        print_success(f" Process priority set to REALTIME!"); return
                    else: print_warning(f" Failed to set REALTIME priority. Current: {new_priority}. Trying HIGH.")
                except psutil.AccessDenied: print_warning(" Access denied for REALTIME priority. Trying HIGH. Run as administrator.")
                except Exception as e_rt: print_error(f" Error setting REALTIME priority: {e_rt}. Trying HIGH.")
            current_priority = p.nice() 
            if current_priority != target_priority_high and current_priority != target_priority_rt: 
                print_info(f" Attempting to set process priority to HIGH ({target_priority_high}).")
                p.nice(target_priority_high)
                new_priority = p.nice()
                if new_priority == target_priority_high: print_success(f" Process priority set to HIGH.")
                else: print_warning(f" Failed to set HIGH priority. Current: {new_priority}. (Permissions or already higher)")
            elif current_priority == target_priority_high: print_info(f" Process priority is already HIGH.")
            elif current_priority == target_priority_rt: print_info(f" Process priority is already REALTIME (or equivalent).")
            else: print_info(f" Process priority ({current_priority}) is already high.")
        except psutil.NoSuchProcess: print_error(f" Process (PID {pid}) not found for priority settings.")
        except psutil.AccessDenied: print_warning(" Access denied while checking/setting priority. Run as administrator.")
        except Exception as e: print_error(f" Unexpected error while setting priority: {e}")
    else: print_info(f" Skipping priority setting for non-Windows system. System: {sys_platform.system()}.")

def processor_thread_func():
    print_info(" Processor thread started.")
    global gesture_model, gesture_label_encoder, gesture_scaler, stop_event, show_hand_landmarks
    global _mediapipe_model_complexity, _mediapipe_inference_downscale, _mediapipe_reinit_pending, _mediapipe_config_lock
    current_mp_complexity = _mediapipe_model_complexity
    last_raw_frame_version = 0
    normalized_feature_buffer: Optional[np.ndarray] = None
    mode_desc = "Heavy model" if current_mp_complexity == 1 else "Light model"
    print_info(
        f" Initializing MediaPipe hands detector with model_complexity={current_mp_complexity} "
        f"({mode_desc} mode, input scale={_mediapipe_inference_downscale:.2f})."
    )
    hands_detector = mp_hands.Hands(
            static_image_mode=False, max_num_hands=2, model_complexity=current_mp_complexity,
            min_detection_confidence=0.6, min_tracking_confidence=0.6)
    while not stop_event.is_set():
        with _mediapipe_config_lock:
            if _mediapipe_reinit_pending:
                print_status(f" Re-initialization of MediaPipe requested for model_complexity={_mediapipe_model_complexity}...")
                hands_detector.close()
                current_mp_complexity = _mediapipe_model_complexity
                hands_detector = mp_hands.Hands(
                    static_image_mode=False, max_num_hands=2, model_complexity=current_mp_complexity,
                    min_detection_confidence=0.6, min_tracking_confidence=0.6)
                _mediapipe_reinit_pending = False
                print_success(f" MediaPipe hands detector re-initialized with model_complexity={current_mp_complexity}.")
        raw_frame_payload, last_raw_frame_version = raw_frame_slot.read_if_newer(last_raw_frame_version)
        if raw_frame_payload is None:
            time.sleep(0.001)
            continue
        original_bgr_frame, frame_dims = raw_frame_payload
        actual_h, actual_w = frame_dims
        frame_for_processing = original_bgr_frame
        if _mediapipe_inference_downscale < 0.999:
            scaled_w = max(1, int(actual_w * _mediapipe_inference_downscale))
            scaled_h = max(1, int(actual_h * _mediapipe_inference_downscale))
            if scaled_w != actual_w or scaled_h != actual_h:
                frame_for_processing = cv2.resize(original_bgr_frame, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)
        rgb_frame_for_processing = cv2.cvtColor(frame_for_processing, cv2.COLOR_BGR2RGB)
        rgb_frame_for_processing.flags.writeable = False
        results = hands_detector.process(rgb_frame_for_processing)
        frame_for_main_thread = original_bgr_frame
        processed_hands_list: List[Dict[str, Any]] = []
        if results.multi_hand_landmarks and results.multi_handedness:
            if len(results.multi_hand_landmarks) == len(results.multi_handedness):
                for hand_idx, hand_landmarks_mp_item in enumerate(results.multi_hand_landmarks):
                    handedness_info = results.multi_handedness[hand_idx].classification[0]
                    hand_label_mp: str = handedness_info.label.lower()
                    hand_label_app = swap_hand_label(hand_label_mp)
                    landmarks_raw: List[NormalizedLandmarkType] = hand_landmarks_mp_item.landmark
                    hand_processing_info = extract_hand_processing_data(landmarks_raw, actual_w, actual_h)
                    recognized_ml_gesture: str = "None"; ml_confidence: float = 0.0
                    normalized_features = normalize_landmarks_ml(landmarks_raw, normalized_feature_buffer)
                    if normalized_features is not None:
                        normalized_feature_buffer = normalized_features
                        try:
                            features_np = normalized_features.reshape(1, -1)
                            if gesture_scaler and gesture_model and gesture_label_encoder:
                                scaled_features = gesture_scaler.transform(features_np)
                                prediction_proba = gesture_model.predict_proba(scaled_features)
                                ml_confidence = np.max(prediction_proba)
                                predicted_class_idx = np.argmax(prediction_proba)
                                if hasattr(gesture_label_encoder, 'classes_') and predicted_class_idx < len(gesture_label_encoder.classes_):
                                    recognized_ml_gesture = gesture_label_encoder.inverse_transform([predicted_class_idx])[0]
                                else: recognized_ml_gesture = "ErrorIdx"
                            else: recognized_ml_gesture = "ModelErr"
                        except Exception as e_ml:
                            print_error(f" (ML Prediction for {hand_label_app} in ProcThread): {e_ml}."); recognized_ml_gesture = "ErrorML"
                    else: recognized_ml_gesture = "NoNorm"
                    raw_angle_x, raw_angle_y, raw_angle_z = get_hand_rotation_angles(landmarks_raw)
                    hand_facing_camera = is_hand_facing_camera(hand_label_app, raw_angle_y)
                    hand_info_for_main = {
                        "label": hand_label_app, "landmarks_raw": landmarks_raw,
                        "ml_gesture": recognized_ml_gesture, "ml_confidence": ml_confidence,
                        "points_px": hand_processing_info["points_px"],
                        "hand_size_px": hand_processing_info["hand_size_px"],
                        "finger_distance_px": hand_processing_info["finger_distance_px"],
                        "angles": (raw_angle_x, raw_angle_y, raw_angle_z),
                        "index_up": hand_processing_info["index_up"],
                        "middle_up": hand_processing_info["middle_up"],
                        "ring_up": hand_processing_info["ring_up"],
                        "pinky_up": hand_processing_info["pinky_up"],
                        "fingers_are_vertical_for_swipe": hand_processing_info["fingers_vertical_check"], 
                        "hand_facing_camera_for_fingers": hand_facing_camera,
                        "middle_finger_is_vertical_for_shutdown": hand_processing_info["middle_finger_vertical_check"],
                        "hand_forward_angle_condition_for_shutdown": hand_facing_camera,
                        "is_middle_finger_only_for_shutdown": hand_processing_info["middle_up"] and not hand_processing_info["index_up"] and not hand_processing_info["ring_up"] and not hand_processing_info["pinky_up"],
                        "is_pinky_only_up_for_path": hand_processing_info["pinky_up"] and not hand_processing_info["index_up"] and not hand_processing_info["middle_up"] and not hand_processing_info["ring_up"],
                        "current_x_tip": hand_processing_info["current_x_tip"],
                        "current_y_tip": hand_processing_info["current_y_tip"],
                        "wrist_x_for_history": hand_processing_info["wrist_x_for_history"],
                        "pinky_tip_point": hand_processing_info["pinky_tip_point"],
                        "pinky_tip_z": hand_processing_info["pinky_tip_z"]
                    }
                    processed_hands_list.append(hand_info_for_main)
        processed_data_slot.write((frame_for_main_thread, processed_hands_list))
    hands_detector.close()
    print_info(" Processor thread finished.")

def cv_to_qimage(cv_img: np.ndarray) -> Optional[QImage]:
    if cv_img is None: return None
    try:
        height, width, channel = cv_img.shape
        bytes_per_line = 3 * width
        rgb_image = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        q_img = QImage(rgb_image.data, width, height, bytes_per_line, QImage.Format.Format_RGB888)
        return q_img.copy()
    except Exception as e:
        print_error(f" Error converting CV image to QImage: {e}.")
        return None

class HistoryWindow(QWidget): 
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(HISTORY_PANEL_TITLE)
        self.image_label = QLabel(self)
        self.image_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QVBoxLayout(self)
        layout.addWidget(self.image_label)
        self.setLayout(layout)
        self.setMinimumSize(350, 180)
        self.hide()
        ## OPTIMIZATION: Add a cache for the pixmap and a dirty flag.
        self.cached_pixmap: Optional[QPixmap] = None
        self.is_dirty: bool = True

    def update_image_data(self, new_data):
        ## OPTIMIZATION: Only redraw if data has changed.
        if self.is_dirty:
            history_panel_surface_cv = self.render_history(new_data)
            q_history_image = cv_to_qimage(history_panel_surface_cv)
            if q_history_image:
                self.cached_pixmap = QPixmap.fromImage(q_history_image)
                self.update_display()
            self.is_dirty = False

    def render_history(self, hand_data_for_history):
        history_panel_width, history_panel_height = 350, 180
        surface = np.full((history_panel_height, history_panel_width, 3), THEME_HISTORY_BG, dtype=np.uint8)
        font_main = cv2.FONT_HERSHEY_SIMPLEX
        font_scale_small = 0.40
        cv2.line(surface, (10, history_panel_height // 2), (history_panel_width - 10, history_panel_height // 2), THEME_HISTORY_LINES, 1)
        cv2.line(surface, (history_panel_width // 2, 10), (history_panel_width // 2, history_panel_height - 10), THEME_HISTORY_LINES, 1)
        for val_hist in [-100, -50, 0, 50, 100]:
            x_pos_scale = int(np.interp(val_hist, [-100, 100], [20, history_panel_width - 20]))
            cv2.putText(surface, str(val_hist), (x_pos_scale - 10, history_panel_height // 2 - 5), font_main, 0.30, THEME_COLOR_NEUTRAL_TEXT, 1)
        for hand_lbl_hist, data_hist_val in hand_data_for_history.items():
            hist_color = LM_COLOR_LEFT if hand_lbl_hist == "left" else LM_COLOR_RIGHT
            history_points = data_hist_val["dx_history"]
            if len(history_points) > 1:
                for i in range(1, len(history_points)):
                    x1 = int(np.interp(i-1, [0, len(history_points)-1], [20, history_panel_width - 20])); y1 = int(np.interp(history_points[i-1], [-100, 100], [history_panel_height - 20, 20]))
                    x2 = int(np.interp(i, [0, len(history_points)-1], [20, history_panel_width - 20])); y2 = int(np.interp(history_points[i], [-100, 100], [history_panel_height - 20, 20]))
                    cv2.line(surface, (x1,y1), (x2,y2), hist_color, 1)
            if history_points:
                last_dx = history_points[-1]; txt_x_hist = 10 if hand_lbl_hist == "left" else history_panel_width - 70
                cv2.putText(surface, f"{hand_lbl_hist[0].upper()}: {last_dx}", (txt_x_hist, 15), font_main, font_scale_small, hist_color, 1)
        return surface

    def update_display(self):
        if self.cached_pixmap and self.isVisible():
            self.image_label.setPixmap(self.cached_pixmap.scaled(
                self.image_label.size(), 
                Qt.AspectRatioMode.KeepAspectRatio, 
                Qt.TransformationMode.SmoothTransformation
            ))
        elif self.isVisible():
             self.image_label.clear()

    def closeEvent(self, event):
        global show_history_panel
        show_history_panel = toggle_and_save_bool_flag("SHOW_HISTORY_PANEL", True, "History Panel")
        self.hide()
        event.ignore()
        print_status(" History Panel: DISABLED (closed by window 'X').")

class MainWindow(QMainWindow): 
    latest_frame_from_processor: Optional[np.ndarray] = None
    latest_processed_hands_data: List[Dict[str, Any]] = []
    prev_time_fps: float = 0.0
    fps_display: float = 0.0
    _actual_w_global: int = REQUESTED_CAM_WIDTH
    _actual_h_global: int = REQUESTED_CAM_HEIGHT
    _first_frame_dimensions_set = False
    _last_processed_data_version: int = 0
    _next_spotify_refresh_request_time: float = 0.0
    _cached_font_main_px: int = 13
    _cached_font_small_px: int = 11
    _cached_font_frame_height: int = -1

    def __init__(self):
        super().__init__()
        global main_qt_window
        main_qt_window = self
        self.setWindowTitle(WINDOW_NAME)
        initial_window_w, initial_window_h = REQUESTED_CAM_WIDTH, REQUESTED_CAM_HEIGHT
        self.setGeometry(100, 100, initial_window_w, initial_window_h)
        print_info(f" Main window initialized with geometry: {initial_window_w}x{initial_window_h}")
        self.video_widget = OpenGLVideoWidget(self)
        self.setCentralWidget(self.video_widget)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_ui_frame)
        self.is_closing = False
        self.gl_draw_data = {'rects': [], 'lines': [], 'circles': [], 'texts': [], 'frame_size': (REQUESTED_CAM_WIDTH, REQUESTED_CAM_HEIGHT)}
        MainWindow.prev_time_fps = time.perf_counter()

    def start_ui_updates(self):
        self.timer.start(UI_UPDATE_INTERVAL_MS)

    def _maybe_refresh_spotify_state(self, current_loop_time: float) -> None:
        if current_loop_time < MainWindow._next_spotify_refresh_request_time:
            return
        maybe_update_current_song_info()
        MainWindow._next_spotify_refresh_request_time = current_loop_time + max(0.2, SPOTIFY_STATE_TTL * 0.5)

    def _update_cached_processed_payload(self, original_bgr_frame: np.ndarray) -> Optional[Tuple[np.ndarray, List[Dict[str, Any]]]]:
        latest_processed_payload, MainWindow._last_processed_data_version = processed_data_slot.read_if_newer(
            MainWindow._last_processed_data_version
        )
        if latest_processed_payload is not None:
            frame_from_processor, processed_hands_data = latest_processed_payload
            MainWindow.latest_frame_from_processor = frame_from_processor
            MainWindow.latest_processed_hands_data = processed_hands_data
            return latest_processed_payload
        if MainWindow.latest_frame_from_processor is None:
            self.video_widget.set_frame(original_bgr_frame)
            return None
        return MainWindow.latest_frame_from_processor, MainWindow.latest_processed_hands_data

    @staticmethod
    def _get_cached_font_sizes(actual_h: int) -> Tuple[int, int]:
        if MainWindow._cached_font_frame_height != actual_h:
            MainWindow._cached_font_main_px = max(13, int(actual_h * 0.036))
            MainWindow._cached_font_small_px = max(11, int(actual_h * 0.030))
            MainWindow._cached_font_frame_height = actual_h
        return MainWindow._cached_font_main_px, MainWindow._cached_font_small_px

    def update_ui_frame(self):
        global stop_event, cam_global, EMA_ALPHA_VOLUME, show_fps, show_hand_landmarks, show_deadzone_rect, \
               show_history_panel, enable_middle_finger_shutdown, drawing_enabled, show_pinky_path, volume_gestures_enabled, \
               current_song_info, gesture_detected_message, show_ml_gesture_debug, show_mediapipe_mode_debug, \
               choke_pause_activated_and_ignoring, current_spotify_volume_percent, volume_indicator_display_until, \
               priority_gesture_message, priority_message_set_time, GESTURE_PRIORITY_MESSAGE_DURATION, \
               show_window_dimensions, hand_data, history_qt_window, _mediapipe_model_complexity, \
               _mediapipe_inference_downscale
        if stop_event.is_set() or self.is_closing:
            self.timer.stop()
            return
        current_loop_time: float = time.perf_counter()
        raw_bgr_frame_from_cam: Optional[np.ndarray] = cam_global.read() if cam_global else None
        if raw_bgr_frame_from_cam is None:
            if MainWindow.latest_frame_from_processor is not None:
                self.video_widget.set_frame(MainWindow.latest_frame_from_processor)
            return
        original_bgr_frame = raw_bgr_frame_from_cam
        current_frame_h, current_frame_w = original_bgr_frame.shape[:2]
        if not MainWindow._first_frame_dimensions_set:
            MainWindow._actual_w_global = current_frame_w
            MainWindow._actual_h_global = current_frame_h
            print_info(f" First actual frame dimensions: {MainWindow._actual_w_global}x{MainWindow._actual_h_global}.")
            if self.size().width() != MainWindow._actual_w_global or self.size().height() != MainWindow._actual_h_global:
                print_info(f" Resizing window to match actual frame dimensions: {MainWindow._actual_w_global}x{MainWindow._actual_h_global}.")
                self.resize(MainWindow._actual_w_global, MainWindow._actual_h_global)
            MainWindow._first_frame_dimensions_set = True
        actual_w, actual_h = MainWindow._actual_w_global, MainWindow._actual_h_global
        raw_frame_slot.write((original_bgr_frame, (actual_h, actual_w)))
        latest_processed_payload = self._update_cached_processed_payload(original_bgr_frame)
        if latest_processed_payload is None:
            return
        frame_from_processor, processed_hands_data = latest_processed_payload
        gl_draw_data = self.gl_draw_data
        gl_draw_data['rects'].clear()
        gl_draw_data['lines'].clear()
        gl_draw_data['circles'].clear()
        gl_draw_data['texts'].clear()
        gl_draw_data['frame_size'] = (actual_w, actual_h)
        self._maybe_refresh_spotify_state(current_loop_time)
        spotify_snapshot = get_cached_spotify_snapshot()
        cached_playback = spotify_snapshot["playback"]
        cached_has_device = spotify_snapshot["has_device"]
        cached_is_playing = spotify_snapshot["is_playing"]
        cached_has_paused_track = bool(
            cached_has_device and
            cached_playback and
            cached_playback.get("item") and
            not cached_is_playing
        )
        song_info_to_display = spotify_snapshot["song_info"]
        volume_percent_to_display = current_spotify_volume_percent if current_spotify_volume_percent is not None else spotify_snapshot["volume_percent"]
        current_frame_status_message: str = ""
        any_hand_shows_middle_finger_this_frame: bool = False
        font_main_px, font_small_px = self._get_cached_font_sizes(actual_h)
        hud_padding = 5
        history_data_changed = False

        for hand_proc_info in processed_hands_data:
            hand_label = hand_proc_info["label"]
            if hand_label not in hand_data: continue
            h_state = hand_data[hand_label]
            dz_manager: DeadZoneManager = h_state["dz_manager"]
            h_state["current_ml_gesture"] = hand_proc_info["ml_gesture"]
            h_state["current_ml_confidence"] = hand_proc_info["ml_confidence"]
            h_state["angles"] = hand_proc_info["angles"] 
            if not volume_gestures_enabled and h_state["volume_gesture_active"]:
                h_state["volume_gesture_active"] = False
                h_state["volume_accumulated_rotation"] = 0.0
            recognized_ml_gesture = hand_proc_info["ml_gesture"]
            ml_confidence = hand_proc_info["ml_confidence"]
            raw_angle_x, raw_angle_y, raw_angle_z = hand_proc_info["angles"] 
            if not h_state["angle_z_history"] or not h_state["volume_gesture_active"]: 
                h_state["smoothed_angle_z"] = raw_angle_z
                h_state["angle_z_history"].clear()
                for _ in range(h_state["angle_z_history"].maxlen):
                    h_state["angle_z_history"].append(raw_angle_z)
            else: 
                h_state["smoothed_angle_z"] = EMA_ALPHA_VOLUME * raw_angle_z + (1 - EMA_ALPHA_VOLUME) * h_state["smoothed_angle_z"]
                h_state["angle_z_history"].append(raw_angle_z)
            is_gesture_cooldown_passed = current_loop_time - h_state["last_gesture_time"] > GESTURE_COOLDOWN
            is_target_ml = (recognized_ml_gesture == TARGET_GESTURE_FOR_SPOTIFY and ml_confidence >= GESTURE_CONFIDENCE_THRESHOLD)
            is_choke_ml = (recognized_ml_gesture == GESTURE_CHOKE_FOR_PAUSE and ml_confidence >= GESTURE_CONFIDENCE_THRESHOLD)
            is_peace_ml = (recognized_ml_gesture == GESTURE_PEACE_FOR_PLAY and ml_confidence >= GESTURE_CONFIDENCE_THRESHOLD)
            is_volume_ml = (volume_gestures_enabled and recognized_ml_gesture == GESTURE_VOLUME_CONTROL and ml_confidence >= GESTURE_CONFIDENCE_THRESHOLD)
            is_essa_ml = (recognized_ml_gesture == GESTURE_ESSA_FOR_LIKE and ml_confidence >= GESTURE_CONFIDENCE_THRESHOLD)
            action_taken_this_frame = False
            if enable_middle_finger_shutdown and \
               hand_proc_info["is_middle_finger_only_for_shutdown"] and \
               not hand_proc_info["hand_forward_angle_condition_for_shutdown"] and \
               hand_proc_info["middle_finger_is_vertical_for_shutdown"]:
                any_hand_shows_middle_finger_this_frame = True
            if is_choke_ml and is_gesture_cooldown_passed:
                if not choke_pause_activated_and_ignoring and cached_is_playing:
                    spotify_control("pause"); set_priority_message(f"{GESTURE_CHOKE_FOR_PAUSE.capitalize()} - Paused!")
                    choke_pause_activated_and_ignoring = True; action_taken_this_frame = True
                    h_state.update({"volume_gesture_active": False, "last_gesture_time": current_loop_time})
                h_state["last_gesture_time"] = current_loop_time
            elif is_peace_ml and is_gesture_cooldown_passed and cached_has_paused_track:
                spotify_control("play"); set_priority_message(f"{GESTURE_PEACE_FOR_PLAY.capitalize()} - Playing!")
                action_taken_this_frame = True
                h_state.update({"volume_gesture_active": False, "last_gesture_time": current_loop_time})
                h_state["last_gesture_time"] = current_loop_time
            elif is_essa_ml and is_gesture_cooldown_passed:
                spotify_add_current_track_to_liked(); action_taken_this_frame = True
                h_state.update({"volume_gesture_active": False, "last_gesture_time": current_loop_time})
            elif is_volume_ml and is_gesture_cooldown_passed:
                if not h_state["volume_gesture_active"]: 
                    h_state.update({
                        "volume_gesture_active": True, "volume_initial_raw_angle_z": raw_angle_z, 
                        "volume_last_smoothed_angle_z_for_delta_calc": h_state["smoothed_angle_z"], 
                        "volume_accumulated_rotation": 0.0, "last_volume_adjustment_time": current_loop_time, 
                        "last_gesture_time": current_loop_time
                    })
                    current_frame_status_message = f"Volume: Active ({hand_label})"
                    action_taken_this_frame = True
                    print_info(f" Volume '{GESTURE_VOLUME_CONTROL}' active for {hand_label} (Initial raw Z: {raw_angle_z:.1f}, Smoothed Z: {h_state['smoothed_angle_z']:.1f}).")
                else: 
                    current_smoothed_z = h_state["smoothed_angle_z"]
                    last_smoothed_z_for_delta = h_state["volume_last_smoothed_angle_z_for_delta_calc"]
                    delta_this_frame = (current_smoothed_z - last_smoothed_z_for_delta + 540) % 360 - 180
                    h_state["volume_accumulated_rotation"] += delta_this_frame
                    volume_adjusted_in_this_step = False
                    if current_loop_time - h_state["last_volume_adjustment_time"] > VOLUME_ADJUSTMENT_COOLDOWN:
                        if h_state["volume_accumulated_rotation"] > VOLUME_ROTATION_THRESHOLD_DEGREES:
                            spotify_volume_control("up"); volume_adjusted_in_this_step = True
                            print_debug(f" Volume up from {hand_label} (Accumulated dZ: {h_state['volume_accumulated_rotation']:.1f})")
                            h_state["volume_accumulated_rotation"] = 0 
                        elif h_state["volume_accumulated_rotation"] < -VOLUME_ROTATION_THRESHOLD_DEGREES:
                            spotify_volume_control("down"); volume_adjusted_in_this_step = True
                            print_debug(f" Volume down from {hand_label} (Accumulated dZ: {h_state['volume_accumulated_rotation']:.1f})")
                            h_state["volume_accumulated_rotation"] = 0 
                        if volume_adjusted_in_this_step:
                            h_state["last_volume_adjustment_time"] = current_loop_time
                            h_state["last_gesture_time"] = current_loop_time
                    h_state["volume_last_smoothed_angle_z_for_delta_calc"] = current_smoothed_z 
                    current_frame_status_message = f"Volume: Active ({hand_label}, SmZ: {current_smoothed_z:.0f}, Acc.Rot.: {h_state['volume_accumulated_rotation']:.0f})"
                    action_taken_this_frame = True
            if h_state["volume_gesture_active"] and not is_volume_ml and not action_taken_this_frame:
                print_info(f" Volume gesture for {hand_label} deactivated (ML loss).")
                h_state["volume_gesture_active"] = False
                h_state["volume_accumulated_rotation"] = 0.0 
            curr_dz_width = MIN_DYNAMIC_DEADZONE_WIDTH
            points_px = hand_proc_info["points_px"]
            curr_x_tip, curr_y_tip = hand_proc_info["current_x_tip"], hand_proc_info["current_y_tip"]
            hand_size_px = hand_proc_info["hand_size_px"]
            deadzone_distance_scale = get_deadzone_distance_scale(hand_size_px, actual_w, actual_h)
            finger_distance_px = hand_proc_info["finger_distance_px"]
            if finger_distance_px > 0.0:
                dist_fingers = max(finger_distance_px, MIN_FINGER_DIST_FOR_DEADZONE_CALC)
                curr_dz_width = int(max(DEADZONE_WIDTH_FACTOR * dist_fingers * deadzone_distance_scale, MIN_DYNAMIC_DEADZONE_WIDTH))
            curr_dz_width = min(curr_dz_width, MAX_INITIAL_DEADZONE_WIDTH_PX)
            are_swipe_fingers_only_up = (
                hand_proc_info["index_up"] and
                hand_proc_info["middle_up"] and
                not hand_proc_info["ring_up"] and
                not hand_proc_info["pinky_up"]
            )
            is_target_ml_and_vertical = (
                is_target_ml and
                hand_proc_info["fingers_are_vertical_for_swipe"] and
                hand_proc_info["hand_facing_camera_for_fingers"]
            )
            should_keep_deadzone_active = (
                is_gesture_cooldown_passed and (
                    (is_target_ml_and_vertical and are_swipe_fingers_only_up) or
                    (
                        dz_manager.is_fingers_gesture_active and
                        are_swipe_fingers_only_up and
                        hand_proc_info["fingers_are_vertical_for_swipe"] and
                        hand_proc_info["hand_facing_camera_for_fingers"]
                    )
                )
            )
            dz_exit_direction, dz_should_draw, dz_rect_info = \
                dz_manager.update(curr_x_tip, curr_y_tip, should_keep_deadzone_active, curr_dz_width)
            if dz_exit_direction == "left":
                spotify_control("prev"); action_taken_this_frame = True
                set_priority_message(f" Swiped left! ({hand_label})")
                h_state["last_gesture_time"] = current_loop_time
                h_state["volume_gesture_active"] = False
            elif dz_exit_direction == "right":
                spotify_control("next"); action_taken_this_frame = True
                set_priority_message(f" Swiped right! ({hand_label})")
                h_state["last_gesture_time"] = current_loop_time
                h_state["volume_gesture_active"] = False
            if dz_should_draw:
                current_frame_status_message = f"Tracking {TARGET_GESTURE_FOR_SPOTIFY.capitalize()}... ({hand_label}, Deadzone: {dz_manager.active_dead_zone_width}px)"
            if show_deadzone_rect and dz_should_draw and dz_rect_info:
                gl_draw_data['rects'].append((*dz_rect_info, DEADZONE_RECT_COLOR, True, DEADZONE_RECT_ALPHA))
            if drawing_enabled and hand_proc_info["is_pinky_only_up_for_path"]:
                pinky_tip_point = hand_proc_info["pinky_tip_point"]
                if pinky_tip_point:
                    h_state["path_points"].append((*pinky_tip_point, hand_proc_info["pinky_tip_z"], current_loop_time))
                    h_state["path_last_time"] = current_loop_time
            if show_history_panel:
                history_data_changed = True
                if dz_manager.is_fingers_gesture_active and dz_manager.dead_zone_anchor_point_fixed_x is not None and dz_manager.dead_zone_anchor_point_dynamic_y is not None:
                    curr_wrist_x_for_history = hand_proc_info["wrist_x_for_history"]
                    dx_h = curr_wrist_x_for_history - dz_manager.dead_zone_anchor_point_fixed_x
                    h_state["dx_history"].append(max(min(dx_h, 100), -100))
                elif len(h_state["dx_history"]) > 0 and not dz_manager.is_fingers_gesture_active and len(h_state["dx_history"]) < h_state["dx_history"].maxlen:
                    h_state["dx_history"].append(h_state["dx_history"][-1])
            elif len(h_state["dx_history"]) > 0:
                h_state["dx_history"].clear()
                history_data_changed = True
            if show_hand_landmarks:
                lm_color = LM_COLOR_LEFT if hand_label == "left" else LM_COLOR_RIGHT
                if points_px.size:
                    gl_draw_data['circles'].append((points_px, lm_color, 3))
                    if points_px.shape[0] > HAND_CONNECTION_MAX_INDEX:
                        line_vertices = points_px[HAND_CONNECTION_ARRAY].reshape(-1, 2)
                        gl_draw_data['lines'].append((line_vertices, lm_color, 2))

        if priority_gesture_message and current_loop_time > priority_message_set_time + GESTURE_PRIORITY_MESSAGE_DURATION: priority_gesture_message = ""
        if priority_gesture_message: gesture_detected_message = priority_gesture_message
        elif current_frame_status_message: gesture_detected_message = current_frame_status_message
        elif not any(h.get("volume_gesture_active", False) or h["dz_manager"].is_fingers_gesture_active for h in hand_data.values()): 
             gesture_detected_message = ""
        if enable_middle_finger_shutdown and any_hand_shows_middle_finger_this_frame:
            _print_colored(" Middle finger shutdown ARMED! Activating!", "DANGER", ConsoleColors.CRITICAL_LABEL, ConsoleColors.FAIL + ConsoleColors.BOLD)
            os.system("shutdown /s /t 0" if sys_platform.system() == "Windows" else "shutdown -h now")
            stop_event.set(); self.close(); return
        
        path_time_left_message = ""
        if show_pinky_path:
            max_time_left = 0.0
            path_point_coords: List[Tuple[int, int]] = []
            path_radius_sum = 0.0
            path_point_count = 0
            for h_label, h_data_p in hand_data.items():
                path_points = h_data_p["path_points"]
                prune_expired_path_points(path_points, current_loop_time, PATH_DISPLAY_TIME)
                for x, y, z, ts in path_points:
                    z_clamp = max(min(z, 0.1), -0.3)
                    radius = int(np.interp(z_clamp, [-0.3, 0.1], [25, 3]))
                    path_point_coords.append((x, y))
                    path_radius_sum += radius
                    path_point_count += 1
                    max_time_left = max(max_time_left, PATH_DISPLAY_TIME - (current_loop_time - ts))
            if path_point_count:
                points_arr = np.asarray(path_point_coords, dtype=np.float32)
                # Note: OpenGL doesn't support per-point size in one draw call easily.
                # We draw all with the average radius for performance.
                avg_radius = path_radius_sum / path_point_count
                gl_draw_data['circles'].append((points_arr, PINKY_COLOR_BGR, avg_radius))
            if max_time_left > 0: path_time_left_message = f"Path clearing in: {max_time_left:.1f}s"
        
        text_y_offset = 20; right_text_y_offset = 20
        if show_fps:
            fps_text = f"FPS: {int(MainWindow.fps_display)}"
            fps_w, _, _ = get_hud_text_metrics(fps_text, font_small_px)
            height_of_fps_text_block = queue_hud_text(gl_draw_data, fps_text, (actual_w - fps_w - 15, right_text_y_offset), THEME_COLOR_FPS, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
            right_text_y_offset += height_of_fps_text_block + 5
        if show_window_dimensions: 
            win_w_disp, win_h_disp = self.size().width(), self.size().height()
            dim_txt = f"Window: {win_w_disp}x{win_h_disp}"
            dw, _, _ = get_hud_text_metrics(dim_txt, font_small_px)
            height_of_dims_text_block = queue_hud_text(gl_draw_data, dim_txt, (actual_w - dw - 30, right_text_y_offset), THEME_COLOR_NEUTRAL_TEXT, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
            right_text_y_offset += height_of_dims_text_block + 5
        if show_mediapipe_mode_debug:
            with _mediapipe_config_lock:
                mp_mode_text = (
                    f"MP Mode: {'Heavy' if _mediapipe_model_complexity == 1 else 'Light'} "
                    f"({_mediapipe_inference_downscale:.2f}x)"
                )
            tw_mp, _, _ = get_hud_text_metrics(mp_mode_text, font_small_px)
            height_of_mp_text_block = queue_hud_text(gl_draw_data, mp_mode_text, (actual_w - tw_mp - 30, right_text_y_offset), THEME_COLOR_FPS, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
            right_text_y_offset += height_of_mp_text_block + 5
        if volume_percent_to_display is not None and current_loop_time < volume_indicator_display_until:
            vol_bar_w, vol_bar_h = 150, 20; bar_mx = 10; bar_x = actual_w - vol_bar_w - bar_mx; bar_y = right_text_y_offset
            gl_draw_data['rects'].append((bar_x, bar_y, vol_bar_w, vol_bar_h, THEME_VOLUME_BAR_BG, True, 1.0))
            gl_draw_data['rects'].append((bar_x, bar_y, vol_bar_w, vol_bar_h, THEME_COLOR_NEUTRAL_TEXT, False, 1.0))
            if volume_percent_to_display > 0: 
                fill_w = int((volume_percent_to_display / 100.0) * vol_bar_w)
                gl_draw_data['rects'].append((bar_x, bar_y, fill_w, vol_bar_h, THEME_VOLUME_BAR_FILL, True, 1.0))
            vol_txt = f"{volume_percent_to_display}%"; tw, th, _ = get_hud_text_metrics(vol_txt, font_small_px)
            txt_x = bar_x + vol_bar_w + 5; txt_y = bar_y + vol_bar_h // 2 + th // 2
            if txt_x + tw > actual_w - 5: txt_x = bar_x - tw - 5
            queue_hud_text(gl_draw_data, vol_txt, (txt_x, txt_y), THEME_COLOR_NEUTRAL_TEXT, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
        if not priority_gesture_message and song_info_to_display:
            text_y_offset += queue_hud_text(gl_draw_data, song_info_to_display, (10, text_y_offset), THEME_COLOR_NEUTRAL_TEXT, font_main_px, THEME_TEXT_BG_COLOR, hud_padding) + 5
        if gesture_detected_message:
            msg_color = THEME_COLOR_PRIMARY_ACCENT
            if GESTURE_CHOKE_FOR_PAUSE.capitalize() in gesture_detected_message: msg_color = THEME_COLOR_NEGATIVE
            elif GESTURE_PEACE_FOR_PLAY.capitalize() in gesture_detected_message: msg_color = THEME_COLOR_POSITIVE
            elif GESTURE_ESSA_FOR_LIKE.upper() in gesture_detected_message.upper(): msg_color = THEME_COLOR_LIKE_GESTURE
            elif priority_gesture_message and gesture_detected_message == priority_gesture_message and any(s in gesture_detected_message for s in ["Volume", "Error", "Loading", "Finger Dist", "MedPipe Mode"]): msg_color = THEME_COLOR_SECONDARY_ACCENT
            elif "Volume: Active" in gesture_detected_message: msg_color = THEME_COLOR_SECONDARY_ACCENT
            elif TARGET_GESTURE_FOR_SPOTIFY.capitalize() in gesture_detected_message: msg_color = THEME_COLOR_PRIMARY_ACCENT
            elif "Swiped" in gesture_detected_message: msg_color = (0, 200, 255)
            text_y_offset += queue_hud_text(gl_draw_data, gesture_detected_message, (10, text_y_offset), msg_color, font_main_px, THEME_TEXT_BG_COLOR, hud_padding) + 5
        if show_ml_gesture_debug and MainWindow.latest_processed_hands_data:
            ml_debug_y = text_y_offset
            for h_info_ml in MainWindow.latest_processed_hands_data:
                ml_gest,ml_conf = h_info_ml["ml_gesture"],h_info_ml["ml_confidence"]
                vert_dbg = h_info_ml.get("fingers_are_vertical_for_swipe", "N/A")
                facing_dbg = h_info_ml.get("hand_facing_camera_for_fingers", "N/A")
                smoothed_z_dbg = hand_data[h_info_ml['label']]["smoothed_angle_z"]
                ml_txt = (
                    f"{h_info_ml['label'].capitalize()} ML: {ml_gest} ({ml_conf*100:.1f}%) "
                    f"SmZ: {smoothed_z_dbg:.1f} Vert: {vert_dbg} Face: {facing_dbg}"
                )
                ml_debug_y += queue_hud_text(gl_draw_data, ml_txt, (10, ml_debug_y), ML_GESTURE_TEXT_COLOR_BGR, font_small_px, THEME_TEXT_BG_COLOR, hud_padding) + 2
        bottom_right_y = actual_h - 15
        if path_time_left_message:
            tw_p, _, _ = get_hud_text_metrics(path_time_left_message, font_small_px)
            queue_hud_text(gl_draw_data, path_time_left_message, (actual_w - tw_p - 30, bottom_right_y), THEME_COLOR_NEUTRAL_TEXT, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
            bottom_right_y -= 25
        if enable_middle_finger_shutdown:
            mf_msg = "Middle Finger Shutdown ENABLED"
            tw_mf, _, _ = get_hud_text_metrics(mf_msg, font_small_px)
            queue_hud_text(gl_draw_data, mf_msg, (actual_w - tw_mf - 30, bottom_right_y), THEME_COLOR_NEGATIVE, font_small_px, THEME_TEXT_BG_COLOR, hud_padding)
        
        self.video_widget.set_draw_data(gl_draw_data)
        self.video_widget.set_frame(frame_from_processor)
        
        if show_history_panel:
            if history_qt_window is None or not history_qt_window.isVisible(): self.toggle_history_panel_visibility()
            if history_qt_window and history_qt_window.isVisible():
                if history_data_changed:
                    history_qt_window.is_dirty = True
                history_qt_window.update_image_data(hand_data)
        
        curr_time_fps = time.perf_counter(); elapsed_fps = curr_time_fps - MainWindow.prev_time_fps
        if elapsed_fps > 0: MainWindow.fps_display = 1.0 / elapsed_fps
        MainWindow.prev_time_fps = curr_time_fps

    def keyPressEvent(self, event: QKeyEvent): 
        global show_fps, show_hand_landmarks, show_deadzone_rect, \
               show_history_panel, enable_middle_finger_shutdown, drawing_enabled, show_pinky_path, volume_gestures_enabled, \
               show_ml_gesture_debug, show_window_dimensions, show_mediapipe_mode_debug
        key = event.key()
        char_key = ""
        try: char_key = event.text().lower()
        except: pass
        if not char_key: 
            if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
                char_key = chr(key).lower()
            elif key == Qt.Key.Key_L: char_key = 'l'
            elif key == Qt.Key.Key_D: char_key = 'd'
            elif key == Qt.Key.Key_R: char_key = 'r'
            elif key == Qt.Key.Key_H: char_key = 'h'
            elif key == Qt.Key.Key_S: char_key = 's'
            elif key == Qt.Key.Key_P: char_key = 'p'
            elif key == Qt.Key.Key_M: char_key = 'm'
            elif key == Qt.Key.Key_G: char_key = 'g'
        if key == Qt.Key.Key_Escape:
            self.close()
            return
        if char_key == 'l':
            show_fps = toggle_and_save_bool_flag("SHOW_FPS", show_fps, "FPS Display")
            show_hand_landmarks = toggle_and_save_bool_flag("SHOW_HAND_LANDMARKS", show_hand_landmarks, "Hand Landmarks")
            show_window_dimensions = toggle_and_save_bool_flag("SHOW_WINDOW_DIMENSIONS", show_window_dimensions, "Window Dimensions")
            show_mediapipe_mode_debug = toggle_and_save_bool_flag("SHOW_MEDIAPIPE_MODE_DEBUG", show_mediapipe_mode_debug, "MediaPipe Mode Display")
            print_status(f" Toggles switched.")
        elif char_key == 'd':
            show_deadzone_rect = toggle_and_save_bool_flag("SHOW_DEADZONE_RECT", show_deadzone_rect, "Dead Zone Rectangle")
            finger_dist_msg = " No hand for distance."
            active_hand_info = None
            for h_info in MainWindow.latest_processed_hands_data:
                hand_label = h_info['label']
                if hand_label in hand_data and hand_data[hand_label]["dz_manager"].is_fingers_gesture_active:
                    active_hand_info = h_info
                    break
            if active_hand_info:
                dist_px = active_hand_info["finger_distance_px"]
                if dist_px > 0.0:
                    finger_dist_msg = f" Finger Distance ({active_hand_info['label'].capitalize()}): {dist_px:.1f} px"
            set_priority_message(finger_dist_msg)
            print_status(f" Deadzone Rect: {show_deadzone_rect}. {finger_dist_msg}")
        elif char_key == 'r':
            reset_pinky_paths()
            print_info(" Pinky finger paths reset.")
        elif char_key == 'h':
            self.toggle_history_panel_visibility()
        elif char_key == 's':
            enable_middle_finger_shutdown = toggle_and_save_bool_flag("ENABLE_MIDDLE_FINGER_SHUTDOWN", enable_middle_finger_shutdown, "Middle Finger Shutdown")
            if enable_middle_finger_shutdown:
                print_critical(" Middle Finger Shutdown ARMED! Be careful!")
        elif char_key == 'p':
            drawing_enabled = toggle_and_save_bool_flag("DRAWING_ENABLED", drawing_enabled, "Pinky Gesture Drawing")
            show_pinky_path = drawing_enabled
            if not drawing_enabled:
                reset_pinky_paths()
            print_status(f" Pinky Path: {'ENABLED' if drawing_enabled else 'DISABLED'}")
        elif char_key == 'm':
            show_ml_gesture_debug = toggle_and_save_bool_flag("SHOW_ML_GESTURE_DEBUG", show_ml_gesture_debug, "ML Gesture Debug")
        elif char_key == 'v':
            volume_gestures_enabled = toggle_and_save_bool_flag("VOLUME_GESTURES_ENABLED", volume_gestures_enabled, "Volume Gestures")
            if not volume_gestures_enabled:
                for h_state in hand_data.values():
                    h_state["volume_gesture_active"] = False
                    h_state["volume_accumulated_rotation"] = 0.0
            vg_state = 'ENABLED' if volume_gestures_enabled else 'DISABLED'
            set_priority_message(f" Volume gestures {vg_state}.")
            print_status(f" Volume gestures: {vg_state}")
        elif char_key == 'g':
            global _mediapipe_model_complexity, _mediapipe_reinit_pending, _mediapipe_config_lock
            with _mediapipe_config_lock:
                new_complexity = 1 if _mediapipe_model_complexity == 0 else 0
                _mediapipe_model_complexity = new_complexity
                _mediapipe_reinit_pending = True
                set_key(dotenv_path, "MEDIAPIPE_MODEL_COMPLEXITY", str(new_complexity), quote_mode="never", export=False)
            mode_name = "Heavy model" if new_complexity == 1 else "Light model"
            set_priority_message(f"MediaPipe Mode: {mode_name}")
            print_status(f" Switching MediaPipe model to {new_complexity} ({mode_name}). Re-initialization will occur in the background.")
        else:
            super().keyPressEvent(event)

    def toggle_history_panel_visibility(self): 
        global show_history_panel, history_qt_window
        show_history_panel = toggle_and_save_bool_flag("SHOW_HISTORY_PANEL", show_history_panel, "History Panel")
        if show_history_panel:
            if history_qt_window is None: history_qt_window = HistoryWindow()
            history_qt_window.is_dirty = True # Force redraw on show
            history_qt_window.show(); history_qt_window.activateWindow(); print_status(" History Panel: ENABLED.")
        else:
            if history_qt_window: history_qt_window.hide()
            print_status(" History Panel: DISABLED.")
            
    def resizeEvent(self, event: QResizeEvent): 
        super().resizeEvent(event)
        self.video_widget.resizeGL(event.size().width(), event.size().height())

    def closeEvent(self, event): 
        if self.is_closing: event.accept(); return
        self.is_closing = True; print_info(" Closing window. Cleaning up.")
        self.timer.stop(); stop_event.set()
        if history_qt_window and history_qt_window.isVisible(): history_qt_window.close()
        print_info(" Accepting close."); event.accept()

def main_program() -> None:
    global qt_app, cam_global, processor_tid_global, app_closer, main_qt_window, stop_event, spotify_worker_thread, \
           CLIENT_ID, CLIENT_SECRET, REDIRECT_URI, sp, REQUESTED_CAM_WIDTH, REQUESTED_CAM_HEIGHT, \
           show_fps, show_hand_landmarks, show_deadzone_rect, show_history_panel, \
           enable_middle_finger_shutdown, drawing_enabled, show_pinky_path, show_ml_gesture_debug, \
           show_window_dimensions, volume_gestures_enabled, _mediapipe_model_complexity
    
    if 'stop_event' not in globals(): stop_event = threading.Event()
    qt_app = QApplication.instance() 
    if qt_app is None: qt_app = QApplication(sys.argv)
    app_closer.close_signal.connect(qt_app.quit)
    load_dotenv(dotenv_path=dotenv_path, override=True) 
    CLIENT_ID = os.getenv("SPOTIPY_CLIENT_ID", DEFAULT_SPOTIPY_CLIENT_ID)
    CLIENT_SECRET = os.getenv("SPOTIPY_CLIENT_SECRET", DEFAULT_SPOTIPY_CLIENT_SECRET)
    REDIRECT_URI = os.getenv("SPOTIPY_REDIRECT_URI", DEFAULT_SPOTIPY_REDIRECT_URI)
    if not all([CLIENT_ID, CLIENT_SECRET, REDIRECT_URI]):
        print_warning(" Spotify configuration incomplete. This needs to be corrected.")
        login_dialog = SpotifyLoginDialog()
        result = login_dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            ci = login_dialog.client_id_edit.text().strip()
            cs = login_dialog.client_secret_edit.text().strip()
            ru = login_dialog.redirect_uri_edit.text().strip()
            if not all([ci, cs, ru]):
                exit_with_message(" Spotify configuration data cannot be empty. Exiting.", level="ERROR")
            if not os.path.exists(dotenv_path):
                try:
                    with open(dotenv_path, 'w') as f: pass 
                    print_info(f" .env file created at: {dotenv_path}")
                except IOError as e:
                    exit_with_message(f" Failed to create .env file: {e}. Exiting.", level="CRITICAL")
            set_key(dotenv_path, "SPOTIPY_CLIENT_ID", ci, quote_mode="auto")
            set_key(dotenv_path, "SPOTIPY_CLIENT_SECRET", cs, quote_mode="auto")
            set_key(dotenv_path, "SPOTIPY_REDIRECT_URI", ru, quote_mode="auto")
            print_success(" Spotify data saved to .env.")
            load_dotenv(dotenv_path=dotenv_path, override=True)
            CLIENT_ID = os.getenv("SPOTIPY_CLIENT_ID", DEFAULT_SPOTIPY_CLIENT_ID)
            CLIENT_SECRET = os.getenv("SPOTIPY_CLIENT_SECRET", DEFAULT_SPOTIPY_CLIENT_SECRET)
            REDIRECT_URI = os.getenv("SPOTIPY_REDIRECT_URI", DEFAULT_SPOTIPY_REDIRECT_URI)
        else:
            exit_with_message(" Spotify configuration canceled by user. Exiting.", level="INFO", exit_code=0)
    if not all([CLIENT_ID, CLIENT_SECRET, REDIRECT_URI]):
         exit_with_message(" Spotify configuration incomplete after dialog. Exiting.", level="ERROR")
    print_info(f" Using Spotify client ID: {CLIENT_ID[:4]}...{CLIENT_ID[-4:] if len(CLIENT_ID)>8 else ''}")
    try:
        assert CLIENT_ID is not None and CLIENT_SECRET is not None and REDIRECT_URI is not None
        sp = spotipy.Spotify(auth_manager=SpotifyOAuth(
            client_id=CLIENT_ID, client_secret=CLIENT_SECRET, redirect_uri=REDIRECT_URI,
            scope="user-modify-playback-state user-read-playback-state user-read-currently-playing user-library-modify user-library-read",
            open_browser=False ))
        sp.current_playback()
        print_success(" Connected to Spotify API successfully.")
    except Exception as e:
        exit_with_message(f" Failed to connect to Spotify: {e}. Check .env file. Exiting.", level="ERROR")
    set_windows_high_priority()
    if not load_gesture_model():
        exit_with_message(" Failed to load gesture model. Exiting.", level="CRITICAL")
    camera_index_to_use: int = get_camera_index_interactive(test_w=640, test_h=360, test_fps=60)
    current_requested_w, current_requested_h = REQUESTED_CAM_WIDTH, REQUESTED_CAM_HEIGHT
    try:
        ## OPTIMIZATION: Use the aliased 'sys_platform' to prevent conflicts.
        backend_to_use = cv2.CAP_DSHOW if sys_platform.system() == "Windows" else None
        print_info(f" Attempting to launch camera (index: {camera_index_to_use}, backend: {'DSHOW' if backend_to_use else 'Default'}) with requested resolution {current_requested_w}x{current_requested_h}")
        cam_global = CameraReader(src=camera_index_to_use, width=current_requested_w, height=current_requested_h, fps=60, backend=backend_to_use).start()
        time.sleep(1.0) 
        if cam_global.read() is None: raise RuntimeError(" Camera launched but did not provide initial frame.")
        actual_cam_w, actual_cam_h = cam_global.get_actual_dimensions()
        print_success(f" Camera {camera_index_to_use} launched. Requested: {current_requested_w}x{current_requested_h}, Actual: {actual_cam_w}x{actual_cam_h}.")
    except Exception as e:
        print_critical(f" Failed to initialize camera {camera_index_to_use}: {e}. Retrying.")
        if cam_global: cam_global.stop()
        camera_index_to_use = get_camera_index_interactive(force_scan=True, test_w=640, test_h=360, test_fps=60)
        try:
            backend_to_use = cv2.CAP_DSHOW if sys_platform.system() == "Windows" else None
            cam_global = CameraReader(src=camera_index_to_use, width=current_requested_w, height=current_requested_h, fps=60, backend=backend_to_use).start()
            time.sleep(1.0); 
            if cam_global.read() is None: raise RuntimeError(" Camera launched (on retry), but did not provide initial frame. Exiting.")
            actual_cam_w, actual_cam_h = cam_global.get_actual_dimensions()
            print_success(f" Camera {camera_index_to_use} launched after retry. Requested: {current_requested_w}x{current_requested_h}, Actual: {actual_cam_w}x{actual_cam_h}.")
        except Exception as e_retry: exit_with_message(f" Still failed to launch camera after retry: {e_retry}. Exiting.", level="CRITICAL")
    spotify_worker_thread = threading.Thread(target=spotify_worker_loop, daemon=True, name="SpotifyWorkerThread")
    spotify_worker_thread.start()
    processor_tid_global = threading.Thread(target=processor_thread_func, daemon=True, name="ProcessorThread")
    processor_tid_global.start()
    update_current_song_info()
    main_qt_window = MainWindow() 
    main_qt_window.show(); main_qt_window.start_ui_updates()
    exit_c = 0
    try:
        print_info(" Running PySide6 event loop...")
        exit_c = qt_app.exec()
    except KeyboardInterrupt:
        print_info(" KeyboardInterrupt during app.exec(). Exiting.")
        stop_event.set()
        if main_qt_window: main_qt_window.close()
    finally:
        print_info(" 'finally' block of main program. Cleaning up.")
        stop_event.set()
        if main_qt_window and not main_qt_window.is_closing:
            QTimer.singleShot(0, main_qt_window.close)
        if qt_app and hasattr(qt_app, 'processEvents'):
            for _ in range(5): 
                 qt_app.processEvents()
                 time.sleep(0.01)
        print_info(" Stopping CameraReader...")
        if cam_global: cam_global.stop()
        print_info(" Waiting for ProcessorThread...")
        if processor_tid_global and processor_tid_global.is_alive():
            processor_tid_global.join(timeout=1.0) 
            if processor_tid_global.is_alive():
                print_warning(" ProcessorThread did not terminate cleanly.")
        print_info(" Waiting for SpotifyWorkerThread...")
        if spotify_worker_thread and spotify_worker_thread.is_alive():
            spotify_worker_thread.join(timeout=1.0)
            if spotify_worker_thread.is_alive():
                print_warning(" SpotifyWorkerThread did not terminate cleanly.")
        print_success(f" Program finished with exit code: {exit_c}.")

if __name__ == "__main__":
    main_program()
