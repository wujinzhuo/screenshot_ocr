"""
PyInstaller 运行时钩子：为 rapidocr 的动态导入补上顶层模块别名。

背景
----
rapidocr_onnxruntime/rapid_ocr_api.py 里有:

    root_dir = Path(__file__).resolve().parent
    sys.path.append(str(root_dir))
    ...
    TextDetector = self.init_module(config['Det']['module_name'],   # 'ch_ppocr_v3_det'
                                   config['Det']['class_name'])     # 'TextDetector'

也就是说它把自己的包目录塞进 sys.path，然后用**顶层模块名**
ch_ppocr_v3_det / ch_ppocr_v3_rec / ch_ppocr_v2_cls 去 import。
源码运行时这套能成立，因为那些目录就在 sys.path 上。

打包之后就不成立了：
归档里只有 rapidocr_onnxruntime.ch_ppocr_v3_det 这样的子包名，
而 _internal/rapidocr_onnxruntime/ch_ppocr_v3_det/ 目录里只有随包拷过去的
config.yaml、没有 __init__.py，于是 Python 把它当命名空间包导入——
导入"成功"但里面什么都没有，最终报
    AttributeError: module 'ch_ppocr_v3_det' has no attribute 'TextDetector'

做法
----
在 sys.meta_path 最前面插一个 finder，把这几个顶层名重定向到真正的子包。
放在 meta_path[0] 才能抢在 PathFinder 之前，否则又会解析成那个空的命名空间包。
只在真正被 import 时才解析，不会拖慢启动。
"""
import importlib
import importlib.util
import sys

_ALIASES = {
    'ch_ppocr_v3_det': 'rapidocr_onnxruntime.ch_ppocr_v3_det',
    'ch_ppocr_v3_rec': 'rapidocr_onnxruntime.ch_ppocr_v3_rec',
    'ch_ppocr_v2_cls': 'rapidocr_onnxruntime.ch_ppocr_v2_cls',
    # 老版本 rapidocr 用过 v2 的检测模块名，一并兼容
    'ch_ppocr_v2_det': 'rapidocr_onnxruntime.ch_ppocr_v2_det',
    'ch_ppocr_v2_rec': 'rapidocr_onnxruntime.ch_ppocr_v2_rec',
}


class _AliasLoader:
    """把别名模块直接指向已存在的真实模块对象"""

    def __init__(self, real_name):
        self._real_name = real_name

    def create_module(self, spec):
        return importlib.import_module(self._real_name)

    def exec_module(self, module):
        # 真实模块由 import_module 执行过了，这里不需要再做事
        pass


class _AliasFinder:
    """只处理 _ALIASES 里的名字，其余一律放过"""

    def find_spec(self, fullname, path=None, target=None):
        real_name = _ALIASES.get(fullname)
        if real_name is None:
            return None
        try:
            # 确认真实子包确实打进包里了，没打进来就交还给正常的导入流程，
            # 让它抛出更贴近本质的错误
            if importlib.util.find_spec(real_name) is None:
                return None
        except (ImportError, AttributeError, ValueError):
            return None
        return importlib.util.spec_from_loader(fullname, _AliasLoader(real_name))

    # 兼容旧式 API，避免个别 Python 版本走 find_module 分支
    def find_module(self, fullname, path=None):
        spec = self.find_spec(fullname, path)
        return spec.loader if spec else None


if not any(isinstance(finder, _AliasFinder) for finder in sys.meta_path):
    sys.meta_path.insert(0, _AliasFinder())
