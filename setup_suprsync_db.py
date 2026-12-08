"""
Update the OCS_CONFIG_DIR/default.yaml with new database configs
"""
import os
import yaml
from socs.db.suprsync import SupRsyncFilesManager


cfg = yaml.safe_load(open('/home/skyclouds/config/site/default.yaml', 'rb'))
pi_agents =  cfg['hosts']['pi-cloud-camera']['agent-instances']
srs = [x for x in pi_agents if x['agent-class']=='SupRsync']
assert len(srs)==1, f"Found {len(srs)} agents when I should hvae found 1"
args = srs[0]['arguments']

db_path = args[args.index('--db-path') + 1]
archive_name = args[args.index('--archive-name') + 1]
local_file_root = args[args.index('--suprsync-file-root') + 1]

srfm = SupRsyncFilesManager(db_path)

# Needs access to a session to build `known_paths`.
with srfm.Session.begin() as session:
    known_files = srfm.get_known_files(archive_name, session=session)
    known_paths = [f.local_path for f in known_files]

local_paths = []
remote_paths = []

for root, _, files in os.walk(local_file_root):
    for file in files:
        path = os.path.join(root, file)
        path = os.path.abspath(path)
        
        if path not in known_paths:
            local_paths.append(path)
            remote_paths.append(os.path.relpath(path, local_file_root))

print(f"{len(local_paths)} paths to add")
for i in range(len(local_paths)):
    print(local_paths[i])
    srfm.add_file(local_paths[i], remote_paths[i], archive_name)
