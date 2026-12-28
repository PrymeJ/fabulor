"""Earbud gestures and media keys, over MPRIS (Linux).

Earbud taps arrive as Bluetooth media commands. BlueZ turns them into media keys, and the desktop
hands those to the player registered on the session bus as `org.mpris.MediaPlayer2.*`. This module
registers Fabulor there and passes the commands on. Keyboard media keys and the desktop's media
widget come in the same way, so a tap can't be told apart from a key.

Controls only: no title, cover or position is offered.

`MainWindow.start_media_controls` starts it, called from main.py only, so a window made by a test
never registers on the desktop's bus.
"""
import logging
import os
import sys

from PySide6.QtCore import QMetaType, QObject, QTimer, Signal

logger = logging.getLogger(__name__)

SERVICE = "org.mpris.MediaPlayer2.fabulor"
PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
PROPERTIES = "org.freedesktop.DBus.Properties"

# MPRIS method -> the command passed to MainWindow._on_media_command.
COMMANDS = {
    "PlayPause": "play_pause",
    "Play": "play",
    "Pause": "pause",
    "Stop": "pause",
    "Next": "next",
    "Previous": "previous",
}
# Part of the interface, but not supported (CanSeek is False): answered, nothing done.
_IGNORED = {"Seek", "SetPosition", "OpenUri"}

_INTROSPECTION = f"""
<interface name="{ROOT}">
  <method name="Raise"/>
  <method name="Quit"/>
  <property name="CanQuit" type="b" access="read"/>
  <property name="CanRaise" type="b" access="read"/>
  <property name="HasTrackList" type="b" access="read"/>
  <property name="Identity" type="s" access="read"/>
  <property name="DesktopEntry" type="s" access="read"/>
  <property name="SupportedUriSchemes" type="as" access="read"/>
  <property name="SupportedMimeTypes" type="as" access="read"/>
</interface>
<interface name="{PLAYER}">
  {"".join(f'<method name="{m}"/>' for m in COMMANDS)}
  <property name="PlaybackStatus" type="s" access="read"/>
  <property name="Rate" type="d" access="read"/>
  <property name="MinimumRate" type="d" access="read"/>
  <property name="MaximumRate" type="d" access="read"/>
  <property name="Metadata" type="a{{sv}}" access="read"/>
  <property name="CanGoNext" type="b" access="read"/>
  <property name="CanGoPrevious" type="b" access="read"/>
  <property name="CanPlay" type="b" access="read"/>
  <property name="CanPause" type="b" access="read"/>
  <property name="CanSeek" type="b" access="read"/>
  <property name="CanControl" type="b" access="read"/>
</interface>
"""


def _string_list(items=()):
    """A list of strings, typed `as`. A plain empty Python list goes out as `av`, which strict
    receivers refuse."""
    from PySide6.QtDBus import QDBusArgument
    arg = QDBusArgument()
    arg.beginArray(QMetaType(QMetaType.Type.QString))
    for item in items:
        arg.appendVariant(item)
    arg.endArray()
    return arg


def _reply(message, value):
    """A reply holding one value. Not `createReply([value])`: PySide6 sends that list itself as the
    value (`av`), which KDE can't read; it then skips the player."""
    reply = message.createReply()
    reply.setArguments([value])
    return reply


class MediaControls(QObject):
    """Fabulor's MPRIS player. Emits `command` for each command that arrives."""

    command = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._playing = False
        self._has_book = False
        self._bus = None
        self._object = None
        self._service = None

    def start(self) -> bool:
        """Register on the session bus. False (and logged) if that isn't possible; the app works
        without it."""
        if not sys.platform.startswith("linux"):
            return False
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusVirtualObject
        except ImportError:
            logger.warning("media controls: no QtDBus")
            return False
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            logger.warning("media controls: no session bus")
            return False

        controls = self

        class _Object(QDBusVirtualObject):
            def introspect(self, path):
                return _INTROSPECTION

            def handleMessage(self, message, connection):
                return controls._handle(message, connection)

        self._object = _Object(self)
        if not bus.registerVirtualObject(PATH, self._object):
            logger.warning("media controls: could not register %s", PATH)
            return False
        # A second running Fabulor gets its own name, as the MPRIS standard asks.
        for name in (SERVICE, f"{SERVICE}.instance{os.getpid()}"):
            if bus.registerService(name):
                self._service = name
                self._bus = bus
                logger.info("media controls: registered as %s", name)
                return True
        logger.warning("media controls: could not register a name")
        bus.unregisterObject(PATH)
        return False

    def stop(self):
        if self._bus is None:
            return
        self._bus.unregisterService(self._service)
        self._bus.unregisterObject(PATH)
        self._bus = None

    def update(self, playing: bool, has_book: bool):
        """Tell the desktop when the state changed. Called on every UI tick, so it does nothing
        otherwise."""
        if (playing, has_book) == (self._playing, self._has_book):
            return
        before = self.player_properties()
        self._playing, self._has_book = playing, has_book
        changed = {k: v for k, v in self.player_properties().items() if before[k] != v}
        if self._bus is None or not changed:
            return
        from PySide6.QtDBus import QDBusMessage
        signal = QDBusMessage.createSignal(PATH, PROPERTIES, "PropertiesChanged")
        signal.setArguments([PLAYER, changed, _string_list()])
        self._bus.send(signal)

    def player_properties(self) -> dict:
        status = "Playing" if self._playing else "Paused" if self._has_book else "Stopped"
        return {
            "PlaybackStatus": status,
            "Rate": 1.0,
            "MinimumRate": 1.0,
            "MaximumRate": 1.0,
            "Metadata": {},
            "CanGoNext": self._has_book,
            "CanGoPrevious": self._has_book,
            "CanPlay": self._has_book,
            "CanPause": self._has_book,
            "CanSeek": False,
            "CanControl": True,
        }

    def _root_properties(self) -> dict:
        return {
            "CanQuit": False,
            "CanRaise": False,
            "HasTrackList": False,
            "Identity": "Fabulor",
            "DesktopEntry": "fabulor",
            "SupportedUriSchemes": _string_list(),
            "SupportedMimeTypes": _string_list(),
        }

    def _handle(self, message, connection) -> bool:
        """One D-Bus call. True = answered; False lets Qt answer with "unknown method"."""
        try:
            interface, member = message.interface(), message.member()
            if interface == PROPERTIES:
                return self._handle_properties(message, connection)
            # The interface name is optional in a D-Bus call.
            if interface in (PLAYER, "") and member in COMMANDS:
                connection.send(message.createReply())
                # Run after the reply has gone out: opening a file can take a moment.
                QTimer.singleShot(0, self, lambda c=COMMANDS[member]: self.command.emit(c))
                return True
            if interface in (PLAYER, ROOT, "") and member in _IGNORED | {"Raise", "Quit"}:
                connection.send(message.createReply())
                return True
        except Exception:
            logger.exception("media controls: a D-Bus call failed")
        return False

    def _handle_properties(self, message, connection) -> bool:
        from PySide6.QtDBus import QDBusError, QDBusVariant
        args, member = message.arguments(), message.member()
        properties = {ROOT: self._root_properties, PLAYER: self.player_properties}.get(
            args[0] if args else None)
        if member == "GetAll" and properties:
            connection.send(_reply(message, properties()))
            return True
        if member == "Get" and properties and len(args) == 2 and args[1] in properties():
            connection.send(_reply(message, QDBusVariant(properties()[args[1]])))
            return True
        connection.send(message.createErrorReply(
            QDBusError.ErrorType.InvalidArgs, f"{member}{tuple(args)} is not supported"))
        return True
