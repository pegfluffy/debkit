import os
import tomli_w
import tomllib

class _ini_path:
    def __init__(self, ini: dict):
        self.ini = ini

    def __getattr__(self, attr):
        return self.ini[attr]

class arr:
    @staticmethod
    def search_dict(dic, key, value):
        item = next(
            (x for x in dic if x[key] == value),
            None
        )
        return item
class path:
    ini_path = [
        {
            "name": ".dkp",
            "type": "folder",
            "path": ".dkp"
        }
    ]

    @staticmethod
    def get_path(target):
        for i in path.ini_path:
            if i["path"] == target:
                return _ini_path(i)

        return None


class QueueMethod:
    def __init__(self, cls, method_type=None):
        self.cls = cls
        self.method_type = method_type
    def add(self, file:str):
        pass

class ProjectSdk:
    def __init__(self, path="."):
        self.path = os.path.abspath(path)

        self.dkp_path = os.path.join(self.path, ".dkp")
        self.cfg_path = os.path.join(self.dkp_path, "cfg")
        self.queue_path = os.path.join(
                self.dkp_path, 
                "queue"
        )

        self.debian_path = os.path.join(self.path, "DEBIAN")
        self.files_path = os.path.join(
                self.path,
                os.path.join(
                    "data",
                    os.path.join(
                        "data",
                        os.path.join(
                            "com.termux",
                            "files"
                        )
                    )
                )
        )
        self.usr_path = os.path.join(self.files_path,"usr")
        self.usrs_paths = (os.path.join(self.usr_path, "bin"), os.path.join(self.usr_path, "share"), os.path.join(self.usr_path, "lib"))

        os.makedirs(self.cfg_path, exist_ok=True)
        os.makedirs(self.queue_path, exist_ok=True)
        for i in self.usrs_paths:
            os.makedirs(i, exist_ok=True)

        self.path_config = os.path.join(
            self.cfg_path, "path.toml"
        )
        if os.path.exists(os.path.join(self.path, "DEBIAN")):
            a = True
        else:
            a = False
        if not os.path.exists(self.path_config):
            config = {
                "dkp_path": self.dkp_path,
                "actual_path": self.path,
                "debian_path": self.debian_path,
                "files_path": self.files_path,
                "files_path": [{
                    "name": "bin",
                    "where": {
                        "loc1": "None",
                        "loc2": os.path.join(
                            self.files_path,
                            os.path.join(
                                "usr",
                                "bin"
                            )
                        )
                            
                    }
                }
                ],
                "add_queue_files": [{
                    "name":"bin_files",
                    "type":"queue_debian",
                    "files":{
                        "cfg":{
                            "name":"cfg",
                            "type":"config",
                            "where": {
                                "loc1":"None",
                                "loc2":os.path.join(
                                    self.queue_path, 
                                    "bin.toml"
                                )
                            }
                        },
                        "normal":{
                            "name":"bin",
                            "use":"files_path.bin",
                            "where": {
                                "loc1": "None",
                                "loc2": os.path.join(
                                    self.files_path,
                                    os.path.join(
                                        "usr",
                                        "bin"
                                    )
                                )
                            }
                        }
                    }
                }],
                "cfg_paths": {
                    "path_cfg": self.path_config
                },
                "deb_paths":{
                    "exists":a
                }
            }

            with open(self.path_config, "wb") as f:
                tomli_w.dump(config, f)
        with open(self.path_config, "rb") as f:
            config = tomllib.load(f)
            self.config = config
        b = arr.search_dict(self.config["add_queue_files"], "name", "bin")
        if b != None:
            c = b["files"]["cfg"]["where"]["loc2"]
            if not os.path.exists(b["files"]["cfg"]["where"]["loc2"]):
                os.mkdir(c)


    @classmethod
    def queue(cls, method_type=None):
        return QueueMethod(cls, method_type)


class sdk:
    @staticmethod
    def ProjectNewSdk(path2):
        return ProjectSdk(path=path2)

