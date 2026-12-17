import time
import numpy as np
import datetime as dt
import ephem
from cloud_camera.camera import CloudCamera, get_file_from_now, setup_file_logging

site = ephem.Observer()
site.long = "-67.787925"
site.lat = "-22.95999167"
site.elev = 5188 #meters, about

setup_file_logging()
camera = CloudCamera()
camera.set_image_format('Medium Fine JPEG')
camera.set_iso('Auto')

#config = camera.camera.get_config()

#bulb = config.get_child_by_name('eosremoterelease')
#print(bulb.get_value())
#bulb.set_value('None')

#iso = config.get_child_by_name('iso')
#iso.set_value('2500')
#iso.set_value('Auto')
#camera.camera.set_config(config)


wait_time = 15

while True:
    site.date  = ephem.Date(dt.datetime.now())
    sun = ephem.Sun(site)
    sun_el = np.degrees(sun.alt)
    
    if sun_el < -10:
        #nighttime
        #speed='10'
        speed= '25'
    elif sun_el < 0:
        #dusk
        #speed = '1'
        speed = '0.5'
    else:
        #daytime
        #speed = '1/500'  
        speed = '1/1000'  

    camera.set_shutterspeed(speed)
    target = get_file_from_now(speed)
    
    print(site.date, sun_el, speed, target)
    camera.take_photo(target)

    time.sleep(wait_time*60)

