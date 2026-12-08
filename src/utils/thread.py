import logging
from sys import exc_info

from traceback import print_exc
from traceback import format_exc

from PySide6.QtCore import Slot
from PySide6.QtCore import Signal
from PySide6.QtCore import QObject
from PySide6.QtCore import QRunnable

class WorkerSignals(QObject):
    '''
    Defines the signals available from a running worker thread.

    Supported signals are:

    finished
        No data

    error
        tuple (exctype, value, traceback.format_exc() )

    result
        object data returned from processing, anything

    progress
        int indicating % progress

    item_progress
        (item id, state dict) with the DownloadItem progress fields
        (downloads/progress.py); YoutubeDLP.download_video throttles it to ~10/s per item

    '''
    finished = Signal()
    error = Signal(tuple)
    result = Signal(object)
    console = Signal(str)
    progress = Signal(int)
    status = Signal(str, str)  # (item id, status)
    item_progress = Signal(str, object)  # (item id, state dict)

class Worker(QRunnable):
    '''
    Worker thread

    Inherits from QRunnable to handler worker thread setup, signals and wrap-up.

    :param callback: The function callback to run on this worker thread. Supplied args and
                     kwargs will be passed through to the runner.
    :type callback: function
    :param args: Arguments to pass to the callback function
    :param kwargs: Keywords to pass to the callback function

    '''

    def __init__(self,
                 fn,
                 *args, **kwargs):
        # super(Worker, self).__init__()  # Python 2
        # super python 3 style
        super().__init__()

        # Store constructor arguments (re-used for processing)
        console = kwargs.pop('console', False) is True
        progress = kwargs.pop('progress', False) is True
        status = kwargs.pop('status', False) is True
        item_progress = kwargs.pop('item_progress', False) is True

        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

        if progress:
            self.kwargs['progress_callback'] = self.signals.progress
        if console:
            self.kwargs['progress_callback_console'] = self.signals.console
        if status:
            self.kwargs['status_callback'] = self.signals.status
        if item_progress:
            self.kwargs['item_progress_callback'] = self.signals.item_progress

    @Slot()
    def run(self):
        '''
        Initialise the runner function with passed args, kwargs.
        '''

        # Retrieve args/kwargs here; and fire processing using them
        log = logging.getLogger("ytdl.worker")
        log.info("Worker start: %s args=%s", getattr(self.fn, "__name__", self.fn), self.args)
        try:
            result = self.fn(*self.args, **self.kwargs)
        except:
            log.exception("Worker failed: %s", getattr(self.fn, "__name__", self.fn))
            print_exc()
            exctype, value = exc_info()[:2]
            self.signals.error.emit((exctype, value, format_exc()))
        else:
            self.signals.result.emit(result)  # Return the result of the processing
        finally:
            log.info("Worker finished")
            self.signals.finished.emit()  # Done
