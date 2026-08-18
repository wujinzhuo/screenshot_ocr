"""
截屏OCR识别工具 - Windows 打包脚本

用法:
    python build.py                 # 目录版（推荐，启动快）
    python build.py --onefile       # 单文件 exe
    python build.py --console       # 保留控制台窗口，便于看报错
    python build.py --zip           # 打包完顺便压缩成 zip
    python build.py --skip-selftest # 跳过打包后的自检
    python build.py --clean-only    # 只清理 build/dist，不打包
    python build.py --icon-only     # 只重新生成 assets/icon.ico

打包完成后会自动运行 `ScreenshotOCR.exe --selftest`，
实测一次 OCR 来确认模型和 onnxruntime 都正常，避免拿到一个跑不起来的包。
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import zipfile

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
SPEC_FILE = os.path.join(PROJECT_ROOT, 'ScreenshotOCR.spec')
BUILD_DIR = os.path.join(PROJECT_ROOT, 'build')
DIST_DIR = os.path.join(PROJECT_ROOT, 'dist')
APP_NAME = 'ScreenshotOCR'
ASSETS_DIR = os.path.join(PROJECT_ROOT, 'assets')
ICON_ICO = os.path.join(ASSETS_DIR, 'icon.ico')
ICON_SCRIPT = os.path.join(ASSETS_DIR, 'generate_icon.py')

# (导入名, pip 包名)
# 顺序有讲究：onnxruntime 必须排在 PyQt5 之前。
# PyQt5 会把自带的旧版 msvcp140/vcruntime140 加进 DLL 搜索路径，
# 之后再导入 onnxruntime 就会报 "DLL 初始化例程失败"（错误 1114）。
# 这与 main.py 里预加载 onnxruntime 的原因是同一个。
REQUIRED = [
    ('onnxruntime', 'onnxruntime'),
    ('rapidocr_onnxruntime', 'rapidocr-onnxruntime'),
    ('numpy', 'numpy'),
    ('PIL', 'pillow'),
    ('cv2', 'opencv-python'),
    ('mss', 'mss'),
    ('pyperclip', 'pyperclip'),
    ('PyQt5.QtWidgets', 'PyQt5'),
    ('PyInstaller', 'pyinstaller'),
]


def section(title):
    print()
    print('=' * 64)
    print(title)
    print('=' * 64)


def human_size(num_bytes):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if num_bytes < 1024 or unit == 'GB':
            return f'{num_bytes:.1f} {unit}'
        num_bytes /= 1024


def dir_size(path):
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for name in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def detect_vcredist():
    """
    真实检测本机是否装了 VC++ 运行库（x64），返回 (是否可用, 说明)。

    这关系到打包结果能不能用：spec 会把 System32 里的
    msvcp140 / vcruntime140 / concrt140 替换进包内，
    如果本机根本没有这些 DLL，替换会静默落空，
    打出来的包又会带上 PyQt5 自带的旧版运行库，
    onnxruntime 就会在目标机器上报 DLL 初始化失败（错误 1114）。
    """
    import winreg

    key_path = r'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64'
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            installed = winreg.QueryValueEx(key, 'Installed')[0]
            version = winreg.QueryValueEx(key, 'Version')[0]
            if installed:
                return True, f'已安装 (x64)，注册表版本 {version}'
    except OSError:
        pass

    # 注册表查不到不代表没有，直接看 System32 里的文件
    system32 = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    needed = ['vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll', 'concrt140.dll']
    found = [n for n in needed if os.path.isfile(os.path.join(system32, n))]
    if len(found) == len(needed):
        return True, f'注册表无记录，但 System32 中 {len(found)}/{len(needed)} 个运行库文件齐全'
    return False, f'未检测到，System32 中只找到 {len(found)}/{len(needed)} 个：{found}'


def count_exe_icons(exe_path):
    """
    数一下 exe 里到底有几个 RT_ICON 资源。

    这是判断"图标有没有真的换掉"最直接的办法：
    PyInstaller 默认图标只有它自带的那套，我们的 icon.ico 是 9 个尺寸。
    返回 -1 表示没能读出来（不代表失败）。
    """
    if sys.platform != 'win32':
        return -1
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMODULE,
                                       ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p)
        kernel32.LoadLibraryExW.restype = wintypes.HMODULE
        kernel32.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE,
                                            wintypes.DWORD]
        kernel32.EnumResourceNamesW.argtypes = [wintypes.HMODULE, ctypes.c_void_p,
                                                enum_proc, ctypes.c_void_p]
        kernel32.FreeLibrary.argtypes = [wintypes.HMODULE]

        LOAD_LIBRARY_AS_DATAFILE = 0x00000002
        RT_ICON = 3

        module = kernel32.LoadLibraryExW(exe_path, None, LOAD_LIBRARY_AS_DATAFILE)
        if not module:
            return -1

        found = []

        def callback(_hmod, _type, name, _param):
            found.append(name)
            return True

        try:
            kernel32.EnumResourceNamesW(module, RT_ICON, enum_proc(callback), None)
        finally:
            kernel32.FreeLibrary(module)
        return len(found)
    except Exception:
        return -1


def prepare_icon():
    """确保 assets/icon.ico 存在；没有就用生成脚本现做一个"""
    section('2/6 应用图标')

    if os.path.isfile(ICON_ICO):
        try:
            from PIL import Image
            with Image.open(ICON_ICO) as im:
                sizes = sorted(w for w, _ in im.ico.sizes())
            print(f'  [OK]   {ICON_ICO}')
            print(f'         尺寸 {sizes}，{human_size(os.path.getsize(ICON_ICO))}')
            return True
        except Exception as e:
            print(f'  [警告] 现有 icon.ico 无法解析（{type(e).__name__}: {e}），重新生成')

    if not os.path.isfile(ICON_SCRIPT):
        print(f'  [警告] 既没有 icon.ico，也找不到生成脚本 {ICON_SCRIPT}')
        print('         将使用 PyInstaller 默认图标。')
        return False

    print(f'  未找到 icon.ico，运行 {os.path.relpath(ICON_SCRIPT, PROJECT_ROOT)} 生成')
    result = subprocess.run([sys.executable, ICON_SCRIPT], cwd=PROJECT_ROOT)
    if result.returncode != 0 or not os.path.isfile(ICON_ICO):
        print('  [警告] 图标生成失败，将使用 PyInstaller 默认图标。')
        return False
    print(f'  [OK]   已生成 {ICON_ICO}')
    return True


def check_environment():
    """检查解释器和依赖，缺什么直接报出来，别等 PyInstaller 跑一半才失败"""
    section('1/6 环境检查')

    if sys.platform != 'win32':
        print(f'当前系统是 {sys.platform}，本脚本只用于生成 Windows 可执行文件。')
        return False

    bits = 64 if sys.maxsize > 2 ** 32 else 32
    print(f'解释器 : {sys.executable}')
    print(f'版本   : {sys.version.split()[0]} ({bits} 位)')
    if bits != 64:
        print('警告: onnxruntime 官方轮子只提供 64 位，32 位解释器无法打包。')
        return False

    missing = []
    for module, package in REQUIRED:
        try:
            __import__(module)
            print(f'  [OK]   {package}')
        except Exception as e:
            print(f'  [缺失] {package}  ({type(e).__name__}: {e})')
            missing.append(package)

    if missing:
        print()
        print('请先安装缺失的依赖:')
        print(f'  "{sys.executable}" -m pip install ' + ' '.join(missing))
        return False

    vc_ok, vc_desc = detect_vcredist()
    print(f'  [{"OK" if vc_ok else "警告"}]   VC++ 运行库: {vc_desc}')
    if not vc_ok:
        print()
        print('  本机缺少 VC++ 运行库，打进包里的运行库会不完整，')
        print('  目标机器上 onnxruntime 很可能报 DLL 初始化失败。请先安装:')
        print('    https://aka.ms/vs/17/release/vc_redist.x64.exe')

    if not os.path.isfile(SPEC_FILE):
        print(f'找不到 spec 文件: {SPEC_FILE}')
        return False

    return True


def clean(keep_dist=False):
    """清理上一次的构建产物"""
    section('3/6 清理旧产物')
    targets = [BUILD_DIR] if keep_dist else [BUILD_DIR, DIST_DIR]
    for path in targets:
        if os.path.isdir(path):
            print(f'删除 {path}')
            shutil.rmtree(path, ignore_errors=True)
        else:
            print(f'跳过 {path}（不存在）')

    # 顺手清掉 __pycache__，避免旧字节码被打进包
    removed = 0
    for dirpath, dirnames, _ in os.walk(PROJECT_ROOT):
        for name in list(dirnames):
            if name == '__pycache__':
                shutil.rmtree(os.path.join(dirpath, name), ignore_errors=True)
                dirnames.remove(name)
                removed += 1
    print(f'清理 __pycache__ 目录 {removed} 个')


def run_pyinstaller(onefile, console):
    """调用 PyInstaller"""
    section('4/6 执行 PyInstaller')

    env = os.environ.copy()
    env['SOCR_ONEFILE'] = '1' if onefile else '0'
    env['SOCR_CONSOLE'] = '1' if console else '0'

    mode = '单文件 (onefile)' if onefile else '目录 (onedir)'
    print(f'打包模式 : {mode}')
    print(f'控制台   : {"保留" if console else "隐藏"}')

    cmd = [sys.executable, '-m', 'PyInstaller', SPEC_FILE,
           '--noconfirm', '--distpath', DIST_DIR, '--workpath', BUILD_DIR]
    print('命令     : ' + ' '.join(cmd))
    print()

    started = time.time()
    result = subprocess.run(cmd, cwd=PROJECT_ROOT, env=env)
    elapsed = time.time() - started

    if result.returncode != 0:
        print(f'\nPyInstaller 失败，退出码 {result.returncode}')
        return None

    print(f'\nPyInstaller 完成，耗时 {elapsed:.1f} 秒')

    exe_path = (os.path.join(DIST_DIR, f'{APP_NAME}.exe') if onefile
                else os.path.join(DIST_DIR, APP_NAME, f'{APP_NAME}.exe'))
    if not os.path.isfile(exe_path):
        print(f'构建结束但没找到可执行文件: {exe_path}')
        return None
    return exe_path


def verify_payload(exe_path, onefile):
    """检查模型文件是否真的被打进去了（单文件模式下无法检查，跳过）"""
    section('5/6 产物检查')

    print(f'可执行文件 : {exe_path}')
    print(f'大小       : {human_size(os.path.getsize(exe_path))}')

    icon_count = count_exe_icons(exe_path)
    if icon_count > 0:
        print(f'exe 内图标 : {icon_count} 个尺寸'
              f'{"" if icon_count > 1 else "（只有 1 个，注意确认是不是默认图标）"}')
    elif icon_count == 0:
        print('exe 内图标 : 没有图标资源，任务栏会显示空白图标')
    else:
        print('exe 内图标 : 未能读取（不影响使用）')

    if onefile:
        print('单文件模式，内容在运行时才解压，改由自检环节验证。')
        return True

    app_dir = os.path.dirname(exe_path)
    print(f'目录总大小 : {human_size(dir_size(app_dir))}')

    expected = [
        os.path.join('_internal', 'rapidocr_onnxruntime', 'models',
                     'ch_PP-OCRv3_det_infer.onnx'),
        os.path.join('_internal', 'rapidocr_onnxruntime', 'models',
                     'ch_PP-OCRv3_rec_infer.onnx'),
        os.path.join('_internal', 'rapidocr_onnxruntime', 'config.yaml'),
        os.path.join('_internal', 'assets', 'icon.ico'),
    ]
    all_found = True
    for rel in expected:
        full = os.path.join(app_dir, rel)
        if os.path.isfile(full):
            print(f'  [OK]   {rel}  ({human_size(os.path.getsize(full))})')
        else:
            print(f'  [缺失] {rel}')
            all_found = False

    # 确认打进去的 VC++ 运行库不是 PyQt5 那份旧的
    system32 = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    for dirpath, _, filenames in os.walk(app_dir):
        for name in filenames:
            if name.lower() in ('msvcp140.dll', 'vcruntime140.dll'):
                bundled = os.path.getsize(os.path.join(dirpath, name))
                ref = os.path.join(system32, name)
                if os.path.isfile(ref):
                    same = bundled == os.path.getsize(ref)
                    rel = os.path.relpath(os.path.join(dirpath, name), app_dir)
                    print(f'  [{"OK" if same else "注意"}]   {rel} '
                          f'{"与 System32 一致" if same else "与 System32 不一致，可能是 PyQt5 的旧版本"}')

    return all_found


def run_selftest(exe_path):
    """跑一次真实 OCR，确认打出来的包能用"""
    section('6/6 打包产物自检')

    log_path = os.path.join(os.path.dirname(exe_path), 'selftest.log')
    if os.path.isfile(log_path):
        os.remove(log_path)

    print('运行: ' + f'"{exe_path}" --selftest')
    print('（首次运行需加载 onnx 模型，请稍候）')
    try:
        proc = subprocess.run([exe_path, '--selftest'], timeout=300,
                              capture_output=True)
    except subprocess.TimeoutExpired:
        print('自检超时（300 秒）。')
        return False

    output = ''
    if os.path.isfile(log_path):
        with open(log_path, encoding='utf-8') as f:
            output = f.read()
    else:
        output = (proc.stdout or b'').decode('utf-8', 'replace')

    print()
    print(output.rstrip() or '(没有拿到自检输出)')
    print()

    passed = proc.returncode == 0 and 'SELFTEST_RESULT: PASS' in output
    if passed:
        print('自检通过：打包后的程序可以正常加载 onnxruntime 并完成识别。')
        if os.path.isfile(log_path):
            os.remove(log_path)
    else:
        print(f'自检失败（退出码 {proc.returncode}）。详见上面的输出。')
    return passed


def make_zip(exe_path, onefile):
    """把产物压缩成 zip 方便分发"""
    section('附加步骤：压缩')

    source = exe_path if onefile else os.path.dirname(exe_path)
    zip_path = os.path.join(DIST_DIR, f'{APP_NAME}-win64.zip')
    if os.path.isfile(zip_path):
        os.remove(zip_path)

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        if onefile:
            zf.write(source, os.path.basename(source))
        else:
            base = os.path.dirname(source)
            for dirpath, _, filenames in os.walk(source):
                for name in filenames:
                    full = os.path.join(dirpath, name)
                    zf.write(full, os.path.relpath(full, base))

    print(f'已生成 {zip_path}  ({human_size(os.path.getsize(zip_path))})')
    return zip_path


def main():
    parser = argparse.ArgumentParser(
        description='把截屏OCR识别工具打包成 Windows 可执行文件')
    parser.add_argument('--onefile', action='store_true',
                        help='打成单文件 exe（体积小但每次启动要解压约 40MB，启动慢）')
    parser.add_argument('--console', action='store_true',
                        help='保留控制台窗口，方便排查启动报错')
    parser.add_argument('--zip', action='store_true', help='打包后压缩成 zip')
    parser.add_argument('--skip-selftest', action='store_true', help='跳过产物自检')
    parser.add_argument('--clean-only', action='store_true',
                        help='只清理 build/dist 目录后退出')
    parser.add_argument('--icon-only', action='store_true',
                        help='只重新生成应用图标后退出')
    args = parser.parse_args()

    print('截屏OCR识别工具 - Windows 打包')
    print(f'项目目录: {PROJECT_ROOT}')

    if args.clean_only:
        clean()
        print('\n清理完成。')
        return 0

    if args.icon_only:
        if os.path.isfile(ICON_ICO):
            os.remove(ICON_ICO)  # 删掉旧的，强制重新生成
        return 0 if prepare_icon() else 1

    if not check_environment():
        return 1

    prepare_icon()

    clean()

    exe_path = run_pyinstaller(args.onefile, args.console)
    if not exe_path:
        return 1

    payload_ok = verify_payload(exe_path, args.onefile)

    selftest_ok = True
    if args.skip_selftest:
        section('6/6 打包产物自检')
        print('已按 --skip-selftest 跳过。建议手动运行一次确认：')
        print(f'  "{exe_path}" --selftest')
    else:
        selftest_ok = run_selftest(exe_path)

    if args.zip and selftest_ok:
        make_zip(exe_path, args.onefile)

    section('结果')
    print(f'可执行文件 : {exe_path}')
    if not args.onefile:
        print(f'分发时请复制整个目录 : {os.path.dirname(exe_path)}')
    print(f'产物检查   : {"通过" if payload_ok else "有缺失项"}')
    print(f'运行自检   : {"通过" if selftest_ok else "未通过"}')

    print()
    vc_ok, vc_desc = detect_vcredist()
    print(f'VC++ 运行库 : {vc_desc}')
    if vc_ok:
        print('包内已带上本机 System32 的 msvcp140 / vcruntime140 / concrt140，')
        print('目标机器一般不需要再单独安装 VC++ Redistributable。')
    else:
        print('本机没有 VC++ 运行库，包内运行库不完整，目标机器需要安装：')
        print('  https://aka.ms/vs/17/release/vc_redist.x64.exe')

    return 0 if (payload_ok and selftest_ok) else 1


if __name__ == '__main__':
    sys.exit(main())
