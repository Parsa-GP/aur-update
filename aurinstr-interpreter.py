# pylint: disable=all
import readline # pylint: disable=unused-import
import logging
from sys import exit # pylint: disable=redefined-builtin
from argparse import ArgumentParser
from os import getenv, path, chdir
import requests as req
from hashlib import sha256
from aurlib import PkgbuildParser
from yaml import safe_load
import json
from subprocess import run, CalledProcessError

__instr_version_support = "1.0"

# Argument parser
parser = ArgumentParser(description="sync-chan!!")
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
  "-p", "--push",
  action="store_true",
  help="Push changes to AUR automatically",
)
parser.add_argument(
  "-c", "--config",
  help="Path to config file",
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
  "reset": "\033[0m",
}
logging._levelToName = { # pylint: disable=protected-access
  logging.CRITICAL: _color["red"]+'CRIT'+_color["reset"],
  logging.ERROR:    _color["red"]+'EROR'+_color["reset"],
  logging.WARNING:  _color["yellow"]+'WARN'+_color["reset"],
  logging.INFO:     _color["cyan"]+'INFO'+_color["reset"],
  logging.DEBUG:    _color["blue"]+'DBUG'+_color["reset"],
}
log = logging.getLogger(__name__)
if _DEBUG:
  log.setLevel(logging.DEBUG)
else:
  log.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter('[%(levelname)s] %(message)s'))
log.addHandler(handler)


class PkgbuildParser:
  def __init__(self, text:str, indent:int=4):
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
    return [PkgbuildParser._unstringify(i) for i in self.text[equindex+2:lbkindex].strip().split("\n")]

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
  try:
    if args.wget:
      run(["wget", "-o", output_file, url], check=True, stderr=-1, text=True)
    else:
      run(["curl", "-o", output_file, url], check=True, stderr=-1, text=True)
  except CalledProcessError as error:
    log.critical(f'downloading {url} failed (exit code: {error.returncode}): {error.stderr}')
    exit(1)

def parse_var(inp:str, varlist:dict) -> str:
  r = inp[:]
  for k in varlist:
    if f"$({k})" in r:
      r = r.replace(f"$({k})", varlist[k])
  return r

def main():
  # Load the instrs.yaml
  with open("instrs.yaml") as f:
    config:dict = safe_load(f)
  
  # Check config version
  if config["ver"] != __instr_version_support:
    log.critical("instrs.yaml version mismatch")
    exit()
  
  # Loop through each repo
  for gh_repo in config["packages"]:
    directory = config["packages"][gh_repo]["wdir"]
    try:
      chdir(directory)
    except FileNotFoundError:
      log.critical('Invalid "wdir" key in instrs.yaml file')
    instrs = config["packages"][gh_repo]["instr"]
    runtime_vars:dict = {}

    # Fetch release info
    r = req.get(_github_api+f"/repos/{gh_repo}/releases/latest")
    try:
      r.raise_for_status()
    except req.HTTPError as e:
      log.critical(f"HTTPError: {str(e.response.status_code)} {r.url}")
      exit()
    release_info:dict = json.loads(r.text)

    # Initialize PKGBUILD Parser
    pkgbuild_path:str = path.join(directory, "PKGBUILD")
    with open(pkgbuild_path) as f:
      pkgbuild = PkgbuildParser(f.read())

    # Loop through each instructs
    for instr in instrs:
      match instr["type"]:
        case "setvar":
          runtime_vars[instr["var"]] = parse_var(instr["value"], runtime_vars)

        case "fetch_info":
          """
            if: "name"
            is: "$(asset_name)"
            get: "url"
            to: asset_url
          """
          log.debug("instr: "+str(instr))
          match instr["key"]:
            case "assets":
              found:bool = False
              for asset_obj in release_info["assets"]:
                if asset_obj[instr["if"]] == parse_var(parse_var(instr["is"], runtime_vars), runtime_vars):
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
          runtime_vars[instr["var"]] = runtime_vars[instr["var"]].replace(parse_var(instr["old"], runtime_vars), instr["new"])

        case "download":
          download_path:str = path.join(directory, parse_var(instr["to"], runtime_vars))
          if path.exists(download_path):
            print(f'{_color["yellow"]}[!]{_color["reset"]} Binary found, Preventing rom redownloading. Make sure the previous download has been successful.')
          else:
            download_file(parse_var(instr["url"], runtime_vars), download_path)

          with open(download_path, "rb") as f:
            new_hash:str = sha256(f.read()).hexdigest()
          log.debug(new_hash+" || "+parse_var(instr["expectedhash"], runtime_vars)+" || "+parse_var(instr["url"], runtime_vars)+" || "+path.join(directory,instr["to"]))
          if new_hash != parse_var(instr["expectedhash"], runtime_vars):
            log.critical("The downloaded file does NOT match the github's hash. Probably got corrupt. Please try again.")
            exit()

        case "pkgbuild":
          log.debug("pkgbuild")
          if not instr.get("index") is None:
            log.debug("index has | "+ instr["key"])
            print(f"pkgbuild.set_list({instr["key"]}, {parse_var(str(instr["to"]), runtime_vars)}, {instr["index"]})")
            pkgbuild.set_list(instr["key"], parse_var(str(instr["to"]), runtime_vars), instr["index"])
          else:
            log.debug("index no | "+ instr["key"])
            pkgbuild.set_var(instr["key"], parse_var(str(instr["to"]), runtime_vars))

          with open(pkgbuild_path, "w", encoding="utf-8") as f:
            f.write(pkgbuild.text)

        case "gen_srcinfo":
          try:
            with open(".SRCINFO", "w", encoding="utf-8") as f:
              run(["makepkg", "--printsrcinfo"], stdout=f, check=True, stderr=-1, text=True)
          except CalledProcessError as error:
            log.critical(f'Generating SRCINFO failed (exit code: {error.returncode}): {error.stderr}')
            exit(1)

        case "test_makepkg":
          try:
            run(["makepkg", "-si"], check=True, stderr=-1, text=True)
          except CalledProcessError as error:
            log.critical(f'"makepkg" failed (exit code: {error.returncode}): {error.stderr}')
            exit(1)

        case "git_push":
          try:
            run(["git", "commit", "-m", release_info["tag_name"]+" update"], check=True, stderr=-1, text=True)
          except CalledProcessError as error:
            log.critical(f'"git commit" failed (exit code: {error.returncode}): {error.stderr}')
            exit(1)

          try:
            run(["git", "push"], check=True, stderr=-1, text=True)
          except CalledProcessError as error:
            log.critical(f'"git push" failed (exit code: {error.returncode}): {error.stderr}')
            exit(1)


if __name__ == "__main__":
  try:
    main()
  except KeyboardInterrupt:
    print()
