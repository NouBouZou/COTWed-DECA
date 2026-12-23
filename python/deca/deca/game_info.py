from deca.util import deca_root
from deca.path import UniPath
import os
import json
import re


game_info_prefixes = [
    '../work/gameinfo',
    'resources/deca/gameinfo',
]


class GameInfo:
    def __init__(self, game_dir, exe_name, game_id):
        self.game_dir = game_dir
        self.exe_name = exe_name
        self.game_id = game_id
        self.archive_version = 3
        self.file_hash_size = 4
        self.oo_decompress_dll = None
        self.area_prefixes = ['']

        self.world_patches = [
            'terrain/hp/patches/',
            'terrain/jc3/patches/'
        ]

        self.world_occluders = [
            'terrain/hp/occluder/',
            'terrain/jc3/occluder/'
        ]

        self.world_navheightfields = [
            'terrain/hp/navheightfield/globalhires/',
            'terrain/jc3/navheightfield/globalhires/'
        ]

        self.world_hm = [
            'terrain/hp/horizonmap/horizon_'            
            'terrain/jc3/horizonmap/horizon_'
        ]

        self.world_ai = [
            'ai/tiles/'
        ]

        self.map_zooms = [0, 1, 2, 3]
        self.map_max_count = 500
        self.map_prefixes = [
            'textures/ui/',
        ]

    def save(self, filename):
        settings = {
            'game_dir': self.game_dir,
            'exe_name': self.exe_name,
            'game_id': self.game_id,
            'archive_paths': self.archive_paths(),
        }

        with open(filename, 'w') as f:
            json.dump(settings, f, indent=2)

    def unarchived_files(self):
        return []

    def archive_paths(self):
        raise NotImplementedError()

    def mdic_ftype(self):
        raise NotImplementedError()

    def navmesh_ftype(self):
        raise NotImplementedError()

    def obc_ftype(self):
        raise NotImplementedError()

    def pfs_ftype(self):
        raise NotImplementedError()

    def file_assoc(self):
        raise NotImplementedError()

    def has_garcs(self):
        return False


def game_file_to_sortable_string(v):
    if v[0:4] == 'game':
        return 'game{:08}'.format(int(v[4:]))
    else:
        return v


def archive_directories(game_info):
    """Folders of the game archives, each with the paths (without extension) of its .tab files in reading order."""
    dir_in = list(game_info.archive_paths())  # a copy: the walk consumes the list
    dir_found = []

    while len(dir_in) > 0:
        d = dir_in.pop(0)
        if UniPath.isdir(d):
            dir_found.append(d)
            files = os.listdir(d)
            for file in files:
                ff = UniPath.join(d, file)
                if UniPath.isdir(ff):
                    dir_in.append(ff)

    for fcat in dir_found:
        if UniPath.isdir(fcat):
            files = os.listdir(fcat)
            ifns = []
            for file in files:
                if file.endswith('.tab'):
                    ifns.append(file[0:-4])
            ifns.sort(key=game_file_to_sortable_string)
            yield fcat, [UniPath.join(fcat, ifn) for ifn in ifns]


def expand_list(data0, envs):
    data_out = data0
    for env in envs:
        data_in = data_out

        if env[1]:
            data_out = []

            for value in env[1]:
                for din in data_in:
                    data_out.append(din.replace(env[0], value))

    data_in = data_out
    data_out = []
    seen = set()
    for value in data_in:
        if value not in seen:
            seen.add(value)
            data_out.append(value)

    return data_out


class GameInfoJson(GameInfo):
    def __init__(self, game_dir, exe_name, jdata):
        GameInfo.__init__(self, game_dir, exe_name, jdata['game_id'])
        self.archive_version = jdata['archive_version']
        self.file_hash_size = jdata['file_hash_size']

        self.oo_decompress_dll = jdata.get('oo_decompress_dll', None)
        if not self.oo_decompress_dll:
            self.oo_decompress_dll = None

        self.map_zooms = jdata['map_zooms']
        self.map_max_count = jdata['map_max_count']
        self.world_indexes = ['{}'.format(v) for v in jdata.get('world_indexes', [])]

        self.area_prefixes = jdata.get('area_prefixes', [])
        self.world_patches = jdata.get('world_patches', [])
        self.world_occluders = jdata.get('world_occluders', [])
        self.world_navheightfields = jdata.get('world_navheightfields', [])
        self.world_hm = jdata.get('world_hm', [])
        self.world_ai = jdata.get('world_ai', [])
        self.map_prefixes = jdata.get('map_prefixes', [])
        self._unarchived_files = jdata.get('unarchived_files', [])
        self._archive_path = jdata.get('archive_paths', [])
        self._mdic_ftype = jdata.get('mdic_ftype', '').split(',')
        self._navmesh_ftype = jdata.get('navmesh_ftype', '').split(',')
        self._obc_ftype = jdata.get('obc_ftype', '').split(',')
        self._pfs_ftype = jdata.get('pfs_ftype', '').split(',')
        self._file_assoc = jdata.get('file_assoc', [])
        self._has_garcs = jdata.get('has_garcs', False)
        self._final_queries = jdata.get('final_queries', [])

        if self.game_dir.endswith('/') or self.game_dir.endswith('\\'):
            gd = self.game_dir[:-1]
        else:
            gd = self.game_dir

        envs = [
            ('${DECA_DIR}', ['.']),
            ('${GAME_DIR}', [gd]),
            ('${AREA_PREFIX}', self.area_prefixes),
            ('${WORLD_INDEX}', self.world_indexes),
        ]

        if self.oo_decompress_dll is not None:
            self.oo_decompress_dll = expand_list([self.oo_decompress_dll], envs)[0]
        self.world_patches = expand_list(self.world_patches, envs)
        self.world_occluders = expand_list(self.world_occluders, envs)
        self.world_navheightfields = expand_list(self.world_navheightfields, envs)
        self.world_hm = expand_list(self.world_hm, envs)
        self.world_ai = expand_list(self.world_ai, envs)
        self.map_prefixes = expand_list(self.map_prefixes, envs)
        self._unarchived_files = expand_list(self._unarchived_files, envs)
        self._archive_paths = expand_list(self._archive_path, envs)

        old_fa = self._file_assoc
        self._file_assoc = []
        for fa in old_fa:
            nfa = {}
            for k, v in fa.items():
                nfa[k.encode('ascii')] = v.split(',')
            self._file_assoc.append(nfa)

    def unarchived_files(self):
        return self._unarchived_files

    def archive_paths(self):
        return self._archive_paths

    def mdic_ftype(self):
        return self._mdic_ftype

    def navmesh_ftype(self):
        return self._navmesh_ftype

    def obc_ftype(self):
        return self._obc_ftype

    def pfs_ftype(self):
        return self._pfs_ftype

    def file_assoc(self):
        return self._file_assoc

    def has_garcs(self):
        return self._has_garcs

    def final_queries(self):
        return self._final_queries


class GameInfoFactory:
    def __init__(self, json_file):
        self.json_file = json_file
        with open(json_file, 'r') as f:
            self.json = json.load(f)

    def create(self, game_dir, exe_name, game_id=None):
        exe_match = self.json.get('exe_match', None)
        exe_not_match = self.json.get('exe_not_match', None)

        full_path = UniPath.join(game_dir, exe_name)

        if game_id is not None and game_id != self.json['game_id']:
            return None

        if exe_match is None or not re.match(exe_match, full_path):
            return None

        if exe_not_match is not None and re.match(exe_not_match, full_path):
            return None

        return GameInfoJson(game_dir, exe_name, self.json)


def determine_game_info(game_dir, exe_name, game_id=None):
    json_files = []
    for prefix0 in game_info_prefixes:
        prefix = os.path.abspath(UniPath.join(deca_root(), prefix0))
        if os.path.isdir(prefix):
            json_files += [UniPath.join(prefix, fn) for fn in os.listdir(prefix) if fn.endswith('json')]

    for fn in json_files:
        factory = GameInfoFactory(fn)
        game_info = factory.create(game_dir, exe_name, game_id)
        if game_info is not None:
            return game_info

    return None


def determine_game(game_dir, exe_name):
    game_info = determine_game_info(game_dir, exe_name)
    if game_info is not None:
        return game_info

    return game_info


def game_info_load(project_file):
    with open(project_file) as f:
        settings = json.load(f)

    game_dir = settings['game_dir']
    exe_name = settings['exe_name']
    game_id = settings['game_id']

    game_info = determine_game_info(game_dir, exe_name, game_id=game_id)
    if game_info is not None:
        return game_info

    raise NotImplementedError()
