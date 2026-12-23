# 외부 사진 판별·누끼 확인 (2026-11-28)

학습에 쓰지 않은 **Wikimedia Commons** 사진(iNaturalist 출처 제외) 중 물 밖에서 찍은 사진 25장으로 실제 API(POST /fish/identify)를 확인했습니다. 사진은 저장소에 넣지 않고 링크만 남깁니다.

## 결과
- 1순위 정답: **22/25 (88%)**
- 확신 기준 0.5: 18장에 답함, 그중 **17장 정답 (94%)**, 7장은 "확인되지 않음"
- 틀린 3장: 감성돔(뜰채 안) → 농어 0.46(확인되지 않음 처리), 우럭(손에 들고 얼굴 근접) → 가자미류 0.71(**틀린 답을 냄**), 붉은 쏨뱅이(도마 위) → 참돔 0.36(확인되지 않음 + 위험 경고)
- 복어는 Commons에 물 밖 사진이 없어 확인하지 못함

## 누끼
- 바닥·얼음·천 위에 놓고 찍은 사진은 물고기만 깔끔하게 남음
- 접시, 뜰채, 손이 함께 찍히면 그 일부가 같이 남음 → 촬영 안내의 "바닥에 내려놓고 위에서 찍기"가 필요한 이유
- 여러 마리가 겹치면 일부가 잘릴 수 있음

## 사용한 사진
| 파일 | 정답 | 판별 | 확신도 | 라이선스 | 원본 |
|---|---|---|---|---|---|
| black_seabream_01 | black_seabream | black_seabream | 0.841 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Acanthopagrus_schlegelii.JPG |
| black_seabream_02 | black_seabream | black_seabream | 0.339 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Black_Porgy.JPG |
| black_seabream_05 | black_seabream | black_seabream | 0.315 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Black_seabream(side.JPG |
| black_seabream_13 | black_seabream | black_seabream | 0.896 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:%E3%82%AF%E3%83%AD%E3%83%80%E3%82%A4.jpg |
| black_seabream_22 | black_seabream | sea_bass | 0.462 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:%EF%BC%96%EF%BC%90%EF%BD%83%EF%BD%8D%E3%82%92%E8%B6%85%E3%81%88%E3%81%9F%E3%82%AF%E3%83%AD%E3%83%80%E3%82%A4.jpg |
| bluegill_12 | bluegill | bluegill | 0.884 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Greengill_sunfish,_Lepomis_macrochirus_x_cyanellus_2.jpg |
| bluegill_20 | bluegill | bluegill | 0.852 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Lepomis_macrochirus_UMFS_2014_2.JPG |
| bluegill_23 | bluegill | bluegill | 0.769 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Pumpkingill_1_(Lepomis_gibbosus_x_macrochirus).jpg |
| crucian_carp_24 | crucian_carp | crucian_carp | 0.833 | CC BY 4.0 | https://commons.wikimedia.org/wiki/File:%E3%82%AE%E3%83%B3%E3%83%96%E3%83%8A_%EF%BC%93D%E3%83%A2%E3%83%87%E3%83%AB_crucian_carp_gibel_Carassius_auratus_langsdorfii_3D_model.jpg |
| goby_02 | goby | goby | 0.895 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Acanthogobius_flavimanus.jpeg |
| goby_08 | goby | goby | 0.835 | CC0 | https://commons.wikimedia.org/wiki/File:IMG_MaHZ.jpg |
| mackerel_01 | mackerel | mackerel | 0.168 | CC BY-SA 2.0 kr | https://commons.wikimedia.org/wiki/File:Godeungeo_jaban_(salted_chub_mackerel).jpg |
| mackerel_16 | mackerel | mackerel | 0.826 | Public domain | https://commons.wikimedia.org/wiki/File:Scomber_japonicus_(Matsuwasaba).jpg |
| mackerel_19 | mackerel | mackerel | 0.919 | CC0 | https://commons.wikimedia.org/wiki/File:Scomber_japonicus_San_Diego.jpg |
| mackerel_23 | mackerel | mackerel | 0.937 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Xarda_(Scomber_spp)_1.jpg |
| mackerel_24 | mackerel | mackerel | 0.94 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Xarda_(Scomber_spp)_2.jpg |
| red_seabream_07 | red_seabream | red_seabream | 0.885 | CC BY-SA 2.0 kr | https://commons.wikimedia.org/wiki/File:Pagrus_major.jpg |
| red_seabream_08 | red_seabream | red_seabream | 0.637 | CC BY-SA 3.0 | https://commons.wikimedia.org/wiki/File:Pagrus_major_Red_seabream_ja01.jpg |
| red_seabream_17 | red_seabream | red_seabream | 0.785 | CC BY 2.0 | https://commons.wikimedia.org/wiki/File:Red_sea_bream.jpg |
| rockfish_01 | rockfish | flounder | 0.705 | Public domain | https://commons.wikimedia.org/wiki/File:Black_Rockfish_Sea_Bass_closeup.JPG |
| scorpionfish_08 | scorpionfish | red_seabream | 0.356 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:RockFish_Sebastiscus_Japanese_Kasago.jpg |
| scorpionfish_14 | scorpionfish | scorpionfish | 0.665 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:Sebastiscus_marmoratus_Notojima.jpg |
| waspfish_09 | waspfish | waspfish | 0.671 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:%E3%83%8F%E3%82%AA%E3%82%B3%E3%82%BC_P._rubripinnis.jpg |
| waspfish_10 | waspfish | waspfish | 0.388 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:%E3%83%8F%E3%82%AA%E3%82%B3%E3%82%BC%E4%B8%8B%E5%87%A6%E7%90%86.jpg |
| waspfish_11 | waspfish | waspfish | 0.408 | CC BY-SA 4.0 | https://commons.wikimedia.org/wiki/File:%E3%83%8F%E3%82%AA%E3%82%B3%E3%82%BC%E8%AA%BF%E7%90%86.jpg |
