# XP2 Console

XP2 차량 제어기(AD · IVI · CWC · MCU) 업데이트와 점검을 한곳에서 하는 Ubuntu용 런처입니다.
데스크톱 앱(GTK)과 터미널 메뉴를 함께 제공합니다.

| 구분 | 메뉴 |
|------|------|
| UPDATE | AD, IVI, CWC, MCU |
| TOOLS | Version Check, PING XP2, SDV Console |
| SETUP | VLAN 129 |

## 요구 사항

- Ubuntu 22.04 이상 (GNOME 데스크톱)
- 패키지: `python3-gi`, `gir1.2-gtk-3.0`, `gir1.2-vte-2.91`, `librsvg2-common`, `adb`, `fastboot`, `usbutils`, `sshpass`, `iproute2`, `udev`, `zenity`
- MCU 업데이트를 하려면 TRACE32가 설치되어 있어야 합니다.
- 차량 연결용 유선 LAN이 필요합니다. Wi-Fi는 VLAN을 쓸 수 없습니다.

빠진 패키지는 처음 실행할 때 알려 주고 설치를 물어봅니다. 직접 설치하려면 다음을 실행합니다.

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91 librsvg2-common \
  adb fastboot usbutils sshpass iproute2 udev zenity
```

## 설치와 실행

### 1. 실행 파일 만들기

```bash
git clone https://github.com/Tuki-Dev-Ops/XP2_Product_Update_Tools.git
cd XP2_Product_Update_Tools
./build.sh
```

빌드가 끝나면 실행 파일 하나(`dist/start_update`)가 만들어지고, 같은 PC에는 바로 설치됩니다.
다른 PC에는 이 `start_update` 파일만 복사하면 됩니다.

### 2. 업데이트 파일 넣기

받은 업데이트 파일은 저장소의 **`packages/`** 폴더에 장비별로 넣습니다 (`AD/` · `IVI/` · `CWC/` · `MCU/` · `NAV/` · `PCAT/`).
폴더마다 `README.md` 에 무엇을 어떻게 넣는지 적혀 있습니다. 넣은 뒤 앱의 **rescan** 을 누르면 TARGET VER 목록에 나옵니다.
홈 폴더나 USB 어디에 두어도 파일 내용으로 장비 · 버전을 알아내지만, `packages/` 에 두면 정리가 쉽습니다.

### 2. 실행

```bash
./start_update              # 앱 실행 (처음이면 설치도 함께)
./start_update --install    # 설치만
./start_update --uninstall  # 메뉴 바로가기 제거
```

설치하면 앱 목록에 **XP2 Console**이 생깁니다. 다음부터는 앱 목록에서 실행하면 됩니다.
화면이 없는 환경(SSH 접속 등)에서는 터미널 메뉴로 열립니다.

### 소스에서 바로 실행

빌드하지 않고 저장소 폴더에서 바로 실행할 수도 있습니다.

```bash
./xp2console        # 터미널 메뉴
./xp2console gui    # 데스크톱 앱
```

## 업데이트 파일 위치

버전 폴더 이름은 `<버전> Version` 형식이어야 합니다. 가장 높은 버전을 자동으로 고릅니다.

```
~/Documents/
├── AP/
│   └── 0.7.1.1 Version/
│       ├── AD/     flash_tool
│       ├── IVI/    ff_all.sh
│       └── CWC/    flash_full_image.sh, flash_nand_only_linux.sh
├── MCU/
│   └── 0.7.1.1 Version/    .elf, IVT blob
└── T32/
    └── bin/pc_linux64/t32marm64
```

위치가 다르면 환경 변수로 지정합니다.

| 변수 | 기본값 | 용도 |
|------|--------|------|
| `AP_BASE` | `~/Documents/AP` | AD · IVI · CWC 패키지 |
| `MCU_BASE` | `~/Documents/MCU` | MCU 이미지 |
| `T32_BIN` | `~/Documents/T32/bin/pc_linux64` | TRACE32 실행 파일 |

현재 인식된 버전과 파일은 `./xp2console status`로 확인할 수 있습니다.

## 사용 가이드

### 화면 구성

- 왼쪽 목록에 장비별 연결 상태가 표시됩니다. 케이블을 꽂거나 뽑으면 바로 바뀝니다.
  - **Ready**: 업데이트할 수 있는 상태
  - **Failed**: 장비가 인식되지 않음 (이유가 함께 표시됨)
  - 장비별 **TARGET VERSION**에서 업데이트 버전을 선택할 수 있습니다. 선택한 버전은 시작 전 화면과 작업 탭에 표시되며, 해당 버전 폴더의 파일로 업데이트합니다.
  - **Start**를 누르면 대상 버전이 표시된 확인 창이 열립니다. **Start / Stop** 중 선택해야 업데이트가 시작됩니다.
- 작업 중 값을 넣어야 하면 화면 아래에 입력창이나 선택 버튼이 나옵니다.
  - **연결 대기**: 케이블이나 JTAG를 연결해야 하는 단계
  - **입력 대기**: 비밀번호나 선택을 입력해야 하는 단계
- 홈 화면의 **LIVE UPDATES**에서 AD · IVI · CWC · T32 작업 상태, 진행률, 현재 단계와 마지막 명령/입력을 실시간으로 함께 확인할 수 있습니다. 작업 탭의 단계와 입력 내용도 같은 화면에 바로 반영됩니다.
- 작업 탭과 홈 현황에는 실행 명령 및 입력 선택이 표시됩니다. 비밀번호 입력은 값 대신 가림 안내만 표시합니다.
- 같은 장비의 업데이트가 진행 중일 때 다시 선택하면 새 작업을 겹쳐 시작하지 않고 기존 작업 탭으로 이동합니다.
- 비밀번호 입력창은 글자가 가려지고, 입력한 값은 로그에 남지 않습니다.
- 작업은 언제든 Stop으로 중단할 수 있습니다. 중단하면 CANCELLED로 표시됩니다.

### 업데이트 순서

업데이트 가이드에 따라 **AD Main + IVI → AD Sub + CWC** 순서로 진행합니다.
IVI와 CWC는 둘 다 adb를 쓰므로 동시에 진행하지 않습니다.

### AD

1. 시작하면 VLAN 129를 자동으로 설정합니다.
2. Main 또는 Sub를 고릅니다.
3. SSH 비밀번호를 물으면 업데이트 가이드에 있는 AD 비밀번호를 입력합니다.
4. 실패하면 복구 화면이 열립니다. 이 화면에서 hostname, 빌드 버전, `bootcount` 값을 보여 주고, 필요하면 `bootcount reset`을 할 수 있습니다.

### IVI

1. USB를 연결하면 IVI를 adb로 찾습니다.
2. bootloader(fastboot) 모드로 자동 전환합니다. 이미 fastboot 상태면 이 단계를 건너뜁니다.
3. `ff_all.sh`로 이미지를 씁니다.

### CWC

1. adb로 연결한 뒤 EDL(QDL) 모드로 전환합니다. 이미 EDL 상태면 이 단계를 건너뜁니다.
2. nand 이미지를 씁니다. 이때 sudo 비밀번호를 묻습니다.
3. 재부팅이 끝날 때까지 기다린 뒤(최대 5분) emmc 이미지를 씁니다.
4. `Does the disk layout look correct?`가 나오면 화면 안내에 따라 답합니다.

### MCU (TRACE32)

1. 업데이트할 대상을 고릅니다. **All**을 고르면 아래 순서로 전부 진행합니다.

   `XVC → RR K → RR N → RH K → RH N → LH K → LH N → CWC`

2. RH · RR · LH는 K만, N만, K → N 중에서 고를 수 있습니다. K를 먼저 해야 합니다.
3. 단계마다 연결할 JTAG를 알려 줍니다. 연결한 뒤 **진행**을 누릅니다. 필요하면 **건너뛰기**를 누릅니다.

   | 대상 | 연결 |
   |------|------|
   | XVC | 조수석 · A 샘플: XVC/HPVC JTAG, B 샘플: S32N(노란색) JTAG |
   | K | 해당 제어기 S32K JTAG |
   | N | 해당 제어기 S32N JTAG |
   | CWC | 운전석 회색 커넥터 |

4. 모두 끝나면 차량을 리셋합니다.

### Version Check

차량 SW 버전을 확인하고 48V 배터리(LBM) 상태를 점검합니다.
처음 쓸 때 보드 비밀번호를 묻습니다. 입력한 값은 `~/.config/vcheck/board.conf`에 저장됩니다.

### PING XP2

제어기 9개에 ping을 보내 응답을 확인합니다. 응답이 없으면 VLAN 경로 문제인지도 함께 알려 줍니다.

| 제어기 | IP |
|--------|----|
| AD Main / Sub | 10.0.11.0 / 10.0.12.0 |
| VC | 10.0.5.0 |
| CWC | 10.0.0.61 |
| IVI PVM / GVM | 10.0.13.0 / 10.0.14.0 |
| GCS LH / RH / RR | 10.42.31.4 / 10.42.38.4 / 10.42.72.4 |

### SDV Console

VLAN을 설정하고 AD Main(`root@10.0.11.0`)에 SSH로 접속한 뒤 `sdv-console`을 실행합니다.
명령은 아래 입력창에 입력하고, 결과는 출력 창에 표시됩니다.

### VLAN 129

차량 LAN에 VLAN 129를 설정합니다. 유선 LAN 포트는 자동으로 찾습니다.
인터넷에 쓰고 있는 포트는 건드리지 않습니다. 설정하기 전에 기존 네트워크 설정을 백업합니다.

```bash
./xp2console vlan                    # 실행
IFACE=enx001122 ./xp2console vlan    # 포트를 직접 지정
DRY=1 ./xp2console vlan              # 바꾸지 않고 미리보기만
```

`setup/vlan.sh`는 다른 파일 없이 혼자 동작하므로, 이 파일만 복사해서 다른 PC에서 써도 됩니다.

## 터미널 명령

```
xp2console              대화형 메뉴
xp2console gui          데스크톱 앱
xp2console ad|ivi|cwc   장비별 업데이트
xp2console mcu          MCU 업데이트
xp2console vcheck       SW 버전 / LBM 확인
xp2console ping         제어기 PING
xp2console sdv          SDV Console
xp2console vlan         VLAN 129 설정
xp2console status       연결 상태와 업데이트 파일 경로
xp2console versions     인식된 버전 폴더 목록
```

## 문제 해결

| 증상 | 확인할 것 |
|------|-----------|
| AD에 접속되지 않음 | 유선 LAN 연결 상태, `./xp2console vlan` 다시 실행 |
| IVI · CWC가 Failed로 표시됨 | USB 케이블, `adb devices` 결과 |
| CWC가 EDL로 바뀐 뒤 진행되지 않음 | `lsusb`에 `05c6:9008` 장치가 보이는지 |
| MCU 단계가 실패함 | JTAG 연결 위치, 차량 전원, TRACE32 경로(`T32_BIN`) |
| 앱이 열리지 않음 | 터미널에서 `./start_update`를 실행해 오류 메시지 확인 |

## 개발

```bash
./build.sh                       # 문법 검사와 테스트를 마친 뒤 dist/start_update 생성
bash tests/selftest.sh           # CLI 테스트 (실제 장비 없이)
python3 tests/test_progress.py   # GUI 입력 감지 테스트
```

| 경로 | 내용 |
|------|------|
| `xp2console` | CLI 본체와 업데이트 흐름 |
| `lib/` | 공통 함수, 화면 출력, TRACE32 처리 |
| `gui/` | GTK 앱 (`xp2gui.py`), 진행 상태와 입력 감지 (`progress.py`) |
| `tools/` | Version Check, PING |
| `setup/` | VLAN 스크립트, 실행 파일 스텁 |
| `assets/icons/` | Lucide 아이콘 (ISC 라이선스) |

비밀번호는 저장소에 넣지 않습니다. 업데이트 가이드 문서를 참고하세요.
