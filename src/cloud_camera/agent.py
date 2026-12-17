## OCS Agent for Cloud Camera

import os
import glob
import logging
import time
import numpy as np
import datetime as dt
import ephem
import txaio
from os import environ

from ocs import ocs_agent, site_config
from ocs.ocs_twisted import TimeoutLock

from cloud_camera.camera import (
    CloudCamera, 
    CameraInUseError,
    get_file_from_now,
    SHUTTER_SPEEDS,
)

from socs.db.suprsync import SupRsyncFilesManager

class TxaioHandler(logging.Handler):
    """Forward standard-library log records to a txaio logger, so messages
    from cloud_camera.camera end up in the OCS agent log.
    """

    def __init__(self, log, level=logging.NOTSET):
        super().__init__(level)
        self.log = log

    def emit(self, record):
        try:
            msg = self.format(record)
            if record.levelno >= logging.CRITICAL:
                emit = self.log.critical
            elif record.levelno >= logging.ERROR:
                emit = self.log.error
            elif record.levelno >= logging.WARNING:
                emit = self.log.warn
            elif record.levelno >= logging.INFO:
                emit = self.log.info
            else:
                emit = self.log.debug
            # Pass the text as a field so braces in it aren't treated as
            # txaio format placeholders.
            emit("{msg}", msg=msg)
        except Exception:
            self.handleError(record)


def forward_logging_to_ocs(log, level=logging.INFO):
    """Route the cloud_camera package's stdlib logging into ``log``."""
    pkg_logger = logging.getLogger('cloud_camera')
    handler = TxaioHandler(log)
    handler.setFormatter(logging.Formatter('%(name)s: %(message)s'))
    pkg_logger.addHandler(handler)
    pkg_logger.setLevel(level)
    pkg_logger.propagate = False


def valid_el(el):
    return -90<el<90
def valid_shutter(s):
    return s in SHUTTER_SPEEDS

class CloudCameraAgent:
    """Cloud Camera Agent for controlling the cloud camera

    Parameters:
        agent (OCSAgent): OCSAgent object from :func:`ocs.ocs_agent.init_site_agent`.

    Attributes:
        agent (OCSAgent): OCSAgent object from :func:`ocs.ocs_agent.init_site_agent`.
        log (txaio.tx.Logger): Logger object used to log events within the
            Agent.
        lock (TimeoutLock): TimeoutLock object used to prevent simultaneous
            commands being sent to hardware.
        camera (CloudCamera): connection to the camera
        site (ephem site): used to set the site of the camera
        _running (bool): Internal tracking of whether the Agent should be
            taking photos or not. This is used to exit the Process loop by changing it to False via the count.stop() command. 
    """

    def __init__(self, agent, save_dir, db_path, archive_name):
        self.agent = agent
        self.log = agent.log
        self.lock = TimeoutLock(default_timeout=5)
        self.camera = None
        self.save_dir = save_dir
        self.db_path = db_path
        self.archive_name = archive_name
        self.site = None
        self._running = False

        self.srfm = SupRsyncFilesManager(db_path)

        #self.agent.register_feed('photo_data', record=True, 
    
    def setup_site(self):
        ### perhaps one day we want these to be parameters
        site = ephem.Observer()
        site.long = "-67.787925"
        site.lat = "-22.95999167"
        site.elev = 5188 #meters, about
        self.site=site
    
    def setup_camera(self):
        if self.camera is not None:
            raise ValueError("I already have a camera")
        camera = CloudCamera()
        try:
            camera.set_image_format('Medium Fine JPEG')
            camera.set_iso('Auto')
        except Exception:
            # Don't leave the USB device claimed by a half-configured camera
            camera.close()
            raise
        self.camera = camera

    def release_camera(self):
        """Close the camera so other processes can claim its USB device."""
        if self.camera is None:
            return
        self.log.info("Releasing camera")
        self.camera.close()
        self.camera = None

    @ocs_agent.param('wait_time', default=900., type=float, check=lambda x: x>5)
    @ocs_agent.param('night_sun_el', default=-10, type=float, check=valid_el)
    @ocs_agent.param(
        'night_shutter', default='25', type=str, check=valid_shutter
    )
    @ocs_agent.param('dusk_sun_el', default=0, type=float, check=valid_el)
    @ocs_agent.param(
        'dusk_shutter', default='0.5', type=str, check=valid_shutter
    )
    @ocs_agent.param(
        'day_shutter', default='1/1000', type=str, check=valid_shutter
    )
    def take_photos_off_sun(self, session, params):
        """take_photos_off_sun()

        **Process** - take photos with the camera where the shutter speed is
        set by the current elevation of the sun

        """
        self.log.info(f"Save directory set to {self.save_dir}")
        with self.lock.acquire_timeout(job='photos-off-sun') as acquired:
            if not acquired:
                self.log.warn(f"Could not start Process because "
                            f"{self.lock.job} is already running")
                return False, "Could not acquire lock"
            
            if self.site is None:
                self.setup_site()
            try:
                if self.camera is None:
                    self.setup_camera()

                self._running=True
                self.log.info("Starting to take photos")

                # Main process loop
                while self._running:
                    self.site.date  = ephem.Date(dt.datetime.now())
                    sun = ephem.Sun(self.site)
                    sun_el = np.degrees(sun.alt)
                
                    if sun_el < params['night_sun_el']: #nighttime
                        speed= params['night_shutter']
                    elif sun_el < params['dusk_sun_el']: #dusk
                        speed = params['dusk_shutter']
                    else: #daytime
                        speed = params['day_shutter']

                    self.camera.set_shutterspeed(speed)
                    target = get_file_from_now(
                        shutter_speed=speed, 
                        basedir=self.save_dir
                    )
                
                    self.log.info(f"Taking photo at {self.site.date}")
                    self.camera.take_photo(target)
                    time.sleep(1)
                   
                    ## find the newly created file
                    candidates = glob.glob(glob.escape(target) + ".*")
                    self.log.info(f"Found candidates {candidates}")
                    if not candidates:
                        self.log.error(
                            f"No file found for {target} after take_photo."
                        )
                        return False, "Did not find the correct file"
                    target = max(candidates, key=os.path.getmtime)

                    self.log.info(f"Adding {target} to suprsync db")
                    remote = os.path.relpath(target, self.save_dir)
                    self.srfm.add_file( target, remote, self.archive_name)
                
                    session.data = {"sun_el": sun_el,
                                    "timestamp": time.time(),
                                    "last_image":target,}
                    # Sleep in short steps so a stop request releases the
                    # camera promptly instead of after the full wait.
                    t_end = time.time() + params['wait_time']
                    while self._running and time.time() < t_end:
                        time.sleep(1)
            except CameraInUseError as e:
                self.log.error("{msg}", msg=str(e))
                return False, "Camera USB device is in use by another process"
            finally:
                self._running = False
                self.release_camera()

        return True, 'Acquisition exited cleanly.'

    def _stop_taking_photos(self, session, params):
        """Stop taking photos."""
        if self._running:
            self._running= False
            return True, 'requested to stop taking photos.'
        else:
            return False, 'camera is not currently taking photos'

def add_agent_args(parser_in=None):
    if parser_in is None:
        from argparse import ArgumentParser as A
        parser_in = A()
    pgroup = parser_in.add_argument_group('Agent Options')
    pgroup.add_argument('--save-dir', type=str, default='tmp',
                        help="Directory to save photos in.")
    pgroup.add_argument('--db-path', type=str, default='suprsync.db',
                        help="Suprsync database.")
    pgroup.add_argument('--archive-name', type=str, default='images',
                        help="Archive name for suprsync.")
    pgroup.add_argument('--mode', type=str, default='acq',
                        choices=['idle', 'acq'],
                        help="Starting action for the Agent. 'acq' starts "
                             "take_photos_off_sun with its default "
                             "parameters; 'idle' waits for a client.")
    return parser_in

def main(args=None):
    # For logging
    txaio.use_twisted()
    txaio.make_logger()

    # Start logging
    txaio.start_logging(level=environ.get("LOGLEVEL", "info"))

    parser = add_agent_args()
    args = site_config.parse_args(
        agent_class='CloudCameraAgent', 
        parser=parser,
        args=args,
    )
    agent, runner = ocs_agent.init_site_agent(args)
    forward_logging_to_ocs(agent.log)
    camera = CloudCameraAgent(
        agent, args.save_dir, args.db_path,
        args.archive_name
    )
    agent.register_process(
        'take_photos_off_sun',
        camera.take_photos_off_sun,
        camera._stop_taking_photos,
        startup=(args.mode == 'acq'),
    )
    
    runner.run(agent, auto_reconnect=True)

if __name__ == '__main__':
    main()
