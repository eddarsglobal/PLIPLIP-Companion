#!/bin/bash
set -e
cd "$PROJECT_DIR"
mkdir -p "$CODESIGNING_FOLDER_PATH/app" "$CODESIGNING_FOLDER_PATH/app_packages"
rsync -a --delete app/ "$CODESIGNING_FOLDER_PATH/app/" --exclude '__pycache__' --exclude '*.pyc'
rsync -a --delete .runtime/packages/ "$CODESIGNING_FOLDER_PATH/app_packages/" --exclude '__pycache__' --exclude '*.pyc' --exclude bin
# Unsigned compile-only builds still need framework packaging. Ad-hoc signing here
# does not create an installable iPhone app or a provisioning profile.
if [ "${CODE_SIGNING_ALLOWED:-YES}" = NO ]; then
  export EXPANDED_CODE_SIGN_IDENTITY=-
fi
source "$PROJECT_DIR/.runtime/Python.xcframework/build/utils.sh"
install_python ".runtime/Python.xcframework" app
install_site_packages ".runtime/Python.xcframework" app_packages
