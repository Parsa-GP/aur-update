# pylint: disable=bad-indentation,missing-function-docstring,missing-module-docstring
import readline # pylint: disable=unused-import
import logging
from argparse import ArgumentParser
from os import getenv, path, chdir
from hashlib import sha256
import json
from subprocess import run, CalledProcessError
import requests as req
from yaml import safe_load

__instr_version_support = "1.0"

# Argument parser
parser = ArgumentParser(description="AUR Package Instructs Interpreter")
parser.add_argument(
  "-d", "--debug",
  action="store_true",
  help="Enable debug mode",
)
parser.add_argument(
  "-w", "--wget",
  action="store_true",
  help="Use wget instead of curl",
)
parser.add_argument(
  "-p", "--path",
  type=str,
  help="The instrs path",
  default="./instrs.yaml"
)
args = parser.parse_args()
_DEBUG = bool(getenv("DEBUG")) or args.debug
_use_wget = bool(getenv("WGET")) or args.wget
_github_api = "https://api.github.com"

# Init logging
_color = {
  "black": "\033[30m", "magenta": "\033[35m",
  "white": "\033[37m", "yellow": "\033[33m",
  "green": "\033[32m", "blue": "\033[34m",
  "cyan":  "\033[36m", "red": "\033[31m",
  "reset": "\033[0m", "bold": "\033[1m",
}
logging._levelToName = { # pylint: disable=protected-access
  logging.CRITICAL: f'{_color["red"]+_color["bold"]}CRIT{_color["reset"]}',
  logging.ERROR:    f'{_color["red"]}EROR{_color["reset"]}',
  logging.WARNING:  f'{_color["yellow"]}WARN{_color["reset"]}',
  logging.INFO:     f'{_color["cyan"]}INFO{_color["reset"]}',
  logging.DEBUG:    f'{_color["blue"]}DBUG{_color["reset"]}',
}
log = logging.getLogger(__name__)
log.setLevel(logging.DEBUG if _DEBUG else logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter('[%(levelname)s] %(message)s'))
log.addHandler(handler)


class PkgbuildParser:
  """ Parsing PKGBUILD  """
  def __init__(self, text, indent:int=4):
    self.text:str = text
    self.indent:int = indent

  @classmethod
  def _unstringify(cls, string:str):
    value = string.strip()
    if value.startswith(("'", '"')):
      value = value[1:]
    if value.endswith(("'", '"')):
      value = value[:-1]
    return value

  def get_var(self, key:str) -> str:
    # pkgver=2.7.0
    keyindex = self.text.index(key)
    equindex = self.text.index("=", keyindex)
    lbkindex = self.text.index("\n", equindex)

    found_value = self.text[equindex+1:lbkindex].strip()
    return PkgbuildParser._unstringify(found_value)

  def set_var(self, key:str, value:str):
    # pkgver=2.8.0
    keyindex = self.text.index(key)
    equindex = self.text.index("=", keyindex)
    lbkindex = self.text.index("\n", equindex)
    var = key+"="+str(value)
    self.text = self.text[:keyindex]+var+self.text[lbkindex:]

  def get_list(self, key:str) -> list[str]:
    # options=('!strip')
    # sha256sums=(
    #   "e752...d956"
    #   "e506...2365"
    # )
    keyindex = self.text.index(key)
    equindex = self.text.index("=(", keyindex)
    lbkindex = self.text.index(")\n", equindex)
    r=[]
    list_items = self.text[equindex+2:lbkindex].strip().split("\n")
    for i in list_items:
      r.append(PkgbuildParser._unstringify(i))
    return r

  def set_list(self, key:str, value:str|list, index:int=None, multiline:bool=True):
    """
      (value:str            )   changing a string's value
      (value:list           )   replace the whole list's items
      (value:str   index:int)   replace an item in the list
    """
    # options=('troll')
    # sha256sums=(
    #   "e752...d956"
    #   "0123...cdef"
    # )
    keyindex:int = self.text.index(key)
    equindex:int = self.text.index("=(", keyindex)
    lbkindex:int = self.text.index(")\n", equindex)

    if isinstance(value, list):
      listval = value
    elif isinstance(value, str):
      if isinstance(index, int):
        listval:list = [i.strip()[1:-1] for i in self.text[equindex+2:lbkindex].strip().split("\n")]
        listval[index] = value
      else:
        listval = value

    if multiline:
      var = key+"=(\n"+"\n".join([f'{" "*self.indent}"{i}"' for i in listval])+"\n"
    else:
      var = key+"=("+" ".join([f'"{i}"' for i in listval])
    self.text = self.text[:keyindex]+var+self.text[lbkindex:]


def download_file(url:str, output_file:str):
  if path.isfile(output_file):
    log.info('Binary found! Preventing from redownloading')
    return

  if args.wget:
    try:
      run(
        ["wget", "-o", output_file, url],
        check=True,
        stderr=-1,
        text=True
      )
    except CalledProcessError as e:
      log.critical('downloading %s failed (exit code: %s): %s', url, e.returncode, e.stderr)
      raise SystemExit(1) from e
  else:
    log.info("Downloaded: 0%")
    response = req.get(url, stream=True)
    total = int(response.headers.get("content-length", 0))
    downloaded = 0
    last_reported = 0

    with open(output_file, "wb") as file:
      for chunk in response.iter_content(chunk_size=8192):
        if chunk:
          file.write(chunk)
          downloaded += len(chunk)

          if total:
            percent = int(downloaded / total * 100)

            if percent >= last_reported + 10:
              last_reported = (percent // 10) * 10
              log.info(f"Downloaded: {last_reported}%")

    log.info("Download complete!")


def parse_var(inp:str, varlist:dict) -> str:
  r = inp[:]
  for k in varlist:
    if f"$({k})" in r:
      r = r.replace(f"$({k})", varlist[k])
  return r


def load_config(config_file) -> dict:
  # Load config
  with open(config_file, encoding="utf-8") as f:
    conf:str = safe_load(f)

  # Check config version
  if conf["ver"] != __instr_version_support:
    log.critical("instrs.yaml version mismatch")
    raise SystemExit(1)

  return conf

def fetch_gh_release(repo:str) -> dict:
  r = req.get(_github_api+f"/repos/{repo}/releases/latest", timeout=10)
  try:
    r.raise_for_status()
  except req.HTTPError as e:
    log.critical("HTTPError: %s %s", str(e.response.status_code), r.url)
    raise SystemExit(1) from e
  return json.loads(r.text)

def execute_instr(instr:dict, runtime_vars:dict[str,str], release_info:dict, repo_path:str, \
                  pkgbuild:PkgbuildParser, pkgbuild_path:str):

  match instr["type"]:
    case "setvar":
      runtime_vars[instr["var"]] = parse_var(instr["value"], runtime_vars)

    case "alert":
      print(instr["text"])

    case "fetch_info":
      #  if: "name"    is: "$(asset_name)"
      #  get: "url"    to: asset_url
      log.debug("instr: %s", str(instr))
      match instr["key"]:
        case "assets":
          found:bool = False
          for asset_obj in release_info["assets"]:
            if asset_obj[instr["if"]] == parse_var(instr["is"], runtime_vars):
              runtime_vars[instr["to"]] = asset_obj[instr["get"]]
              found = True
              break
          if not found:
            log.warning("Criteria not found")

        case "tag_name":
          runtime_vars[instr["to"]] = release_info["tag_name"]

        case _:
          log.info("Not yet implemented")

    case "replace":
      varname = instr["var"]
      runtime_vars[varname] = runtime_vars[varname].replace(
        parse_var(instr["old"], runtime_vars),
        instr["new"]
      )

    case "download":
      download_path:str = path.join(repo_path, parse_var(instr["to"], runtime_vars))

      # Download file
      download_file(
        url=parse_var(instr["url"], runtime_vars),
        output_file=download_path
      )

      # Verify Download
      with open(download_path, "rb") as f:
        file_hash:str = sha256(f.read()).hexdigest()
      log.debug("%s, expected %s", file_hash, parse_var(instr["expectedhash"], runtime_vars))
      if file_hash != parse_var(instr["expectedhash"], runtime_vars):
        log.critical("The downloaded file's hash doesn't match the release hash. Please try again.")
        raise SystemExit(1)

    case "pkgbuild":
      if instr.get("index") is not None:
        pkgbuild.set_list(instr["key"], parse_var(str(instr["to"]), runtime_vars), instr["index"])
      else:
        pkgbuild.set_var(instr["key"], parse_var(str(instr["to"]), runtime_vars))

      with open(pkgbuild_path, "w", encoding="utf-8") as f:
        f.write(pkgbuild.text)

    case "gen_srcinfo":
      try:
        with open(".SRCINFO", "w", encoding="utf-8") as f:
          run(
            args=["makepkg", "--printsrcinfo"],
            stdout=f,
            check=True,
            stderr=-1,
            text=True
          )
      except CalledProcessError as e:
        log.critical('Generating SRCINFO failed (exit code: %s): %s', e.returncode, e.stderr)
        raise SystemExit(1) from e

    case "test_makepkg":
      try:
        run(
          args=["makepkg", "-si"],
          check=True,
          stderr=-1,
          text=True
        )
      except CalledProcessError as e:
        log.critical('"makepkg" failed (exit code: %s): %s', e.returncode, e.stderr)
        raise SystemExit(1) from e

    case "git_push":
      try:
        run(
          args=["git", "commit", "-m", release_info["tag_name"]+" update"],
          check=True,
          stderr=-1,
          text=True
        )
      except CalledProcessError as e:
        log.critical('"git commit" failed (exit code: %s): %s', e.returncode, e.stderr)
        raise SystemExit(1) from e

      try:
        run(["git", "push"], check=True, stderr=-1, text=True)
      except CalledProcessError as e:
        log.critical('"git push" failed (exit code: %s): %s', e.returncode, e.stderr)
        raise SystemExit(1) from e


def main():
  config:dict = load_config(args.path)

  # Loop through each repo
  for repo_gh,repo_config in config["packages"].items():

    # Go to repo folder
    repo_path = repo_config["wdir"]
    if not path.isdir(repo_path):
      log.critical('Invalid "wdir" key in instrs.yaml file')
    chdir(repo_path)

    # Initialize PKGBUILD Parser
    pkgbuild_path:str = path.join(repo_path, "PKGBUILD")
    with open(pkgbuild_path, encoding="utf-8") as f:
      pkgbuild = PkgbuildParser(f.read())

    runtime_vars:dict[str,str] = {}

    # Fetch release info
    release_info:dict = fetch_gh_release(repo_gh)

    # Loop through each instruct
    for instr in repo_config["instr"]:
      log.debug(instr)
      execute_instr(
        instr,
        runtime_vars,
        release_info,
        repo_path,
        pkgbuild,
        pkgbuild_path
      )


if __name__ == "__main__":
  try:
    main()
  except KeyboardInterrupt:
    print()
