# AUR Update
This is a simple script that runs a yml file filled with instructions for updating an AUR repo. It's for my personal usage, and it may have some things you don't like, or some thigs that you may need.

# The `instrs.yml` docs
## `instrs.yml` file structure
```yml
ver: "1.0"

packages:
  user/repo: # github repo path
    wdir: "/home/user/aur/horse_decimator_9000"
    instr:
      - type: typename
        property: value
      ...

  user2/repo: # github repo path
    wdir: "/home/user/aur/dragonsfuckcars-bin"
    instr:
      - type: typename
        property: value
      ...
  
  ...
```
## metadata
### ver
version of instrs file
### packages
each key is the github repo path (excluding the `https://github.com/`) and each key holds instructions about how to update each repo. so every instrs file can update multiple pkgbuild from multiple seperate github repos (updating two different aur packages from the same repo is not yet implemented as it may require increasing the version number).
### wdir
working directory of the repo. put the folder path that contains the pkgbuild and srcinfo and other stuff
### instr
this key holds all the instructions
## all instructions

### `alert`
print in python. usage:
```yml
- type: alert          
  text: "I eat glass shards and it doesn't hurt me." # The degenerate and/or disgusting message you want the user to see, read and potentially jerk off to. Yes, you can even fit an entire fanfic here! Also the text is definitely not a reference to a certain app.
```

### `setvar`
with this instr, you can store variables. you can use these variables with `$()` on places that supports it. usage:
```yml
- type: setvar
  var: appname # variable name
  value: "desktopcleaner-1.0-arch64" # value
```

### `fetch_info`
this fetches info from github api, and you have to select a key from the data, and this instr stores whatever is in that key into a variable. usages:
```yml
## a simple `fetch_info` instr ##
- type: fetch_info
  key: "tag_name" # gets this key from github info
  to: latest_tag # puts it in this variable  
```
```yml
## a `fetch_info` with `if` and `is` ##
- type: fetch_info
  key: "assets" # key to fetch from info given by github api
  if: "name" # optional but has to pair with `is`
  is: "$(asset_name)" # checks if `if` is the value provided here
  get: "browser_download_url" # gets this key
  to: asset_url # ...and puts the value in this variable
```

### `replace`
replaces certain text in a variable and stores it in the same variable. usage:
```yml
- type: replace
  var: appname # variable name
  old: "cock" # the old value to search and replace
  new: "bonk" # the text to replace the old value with
```

### `download`
downloads a file from the scary internet from given url. usage:
```yml
- type: download
  url: "$(asset_url)" # downlaod url
  to: "AppName" # file name to save the file
  expectedhash: "$(asset_hash)" # REQUIRED sha256 hash of the file to verify the download
```

### `pkgbuild`
it replaces a value on a key in the pkgbuild of the pkgbuild file in the [working dir](#wdir). usages:
```yml
## replacing a simple key value ##
- type: pkgbuild
  key: pkgrel # key
  to: "1" # new value (replaces the old one)
```
```yml
## replacing a list ##
- type: pkgbuild
  key: sha256sums # key
  index: 0 # index of the value that we are going to modify
  to: "$(asset_hash)" # new value (replaces the old one)
```
### `gen_srcinfo`
it generates the srcinfo file. if you have a functioning brain, you should put this at the end of your instructions. usage:
```yml
- type: gen_srcinfo
```
### `test_makepkg`
Still in development.
```yml
- type: test_makepkg
```

### `git_push`
Still in development.
```yml
- type: git_push
```
