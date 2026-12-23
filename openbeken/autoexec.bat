startDriver TuyaMCU
tuyaMcu_defWiFiState 4
ShortName "Bedroom Fan"
FriendlyName "Bedroom Fan"
setChannelType 1 Toggle
SetChannelLabel 1 "Power" 1
setChannelType 2 Enum
SetChannelEnum 2 0:Normal 1:Natural 2:Sleep 3:Auto
SetChannelLabel 2 "Mode"
setChannelType 3 Enum
SetChannelEnum 3 1:Lowest 2:Low 3:Medium 4:High 5:Highest
SetChannelLabel 3 "Fan Speed"
setChannelType 5 Toggle
SetChannelLabel 5 "Oscillation" 1
setChannelType 13 Toggle
SetChannelLabel 13 "Beep" 1
setChannelType 15 Toggle
SetChannelLabel 15 "Display" 1
setChannelType 21 Temperature
SetChannelLabel 21 "Temperature"
setChannelType 22 Enum
SetChannelEnum 22 0:Cancel 1:1h 2:2h 3:3h 4:4h 5:5h 6:6h 7:7h 8:8h 9:9h 10:10h 11:11h 12:12h
SetChannelLabel 22 "Timer"
linkTuyaMCUOutputToChannel 1 1 1
linkTuyaMCUOutputToChannel 2 4 2
linkTuyaMCUOutputToChannel 3 2 3
linkTuyaMCUOutputToChannel 5 1 5
linkTuyaMCUOutputToChannel 13 1 13
linkTuyaMCUOutputToChannel 15 1 15
linkTuyaMCUOutputToChannel 21 2 21
linkTuyaMCUOutputToChannel 22 4 22
tuyaMcu_sendQueryState
