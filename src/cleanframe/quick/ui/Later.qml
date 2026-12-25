import QtQuick
// A sheet that is made when it is opened for the first time, so that the window itself is there sooner.
Loader {
    active: false
    function sheet() { active = true; return item }
}
