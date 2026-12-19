#include "CMoveList.h"

#include "CBaldurChitin.h"
#include "CGameArea.h"
#include "CGameEffect.h"
#include "CGameObjectArray.h"
#include "CGameSprite.h"
#include "CInfGame.h"

// 0x5170A0
CMoveListEntry::CMoveListEntry()
{
    m_nSpriteId = CGameObjectArray::INVALID_INDEX;
    m_areaResRef = "";
    m_ptDestination.x = 0;
    m_ptDestination.y = 0;
    m_nFacing = 0;
    m_nDelay = 0;
}

// NOTE: Inlined.
CMoveList::CMoveList()
{
}

// 0x59EAD0
CMoveList::~CMoveList()
{
    ClearAll();
}

// 0x4E71B0
void CMoveList::ClearAll()
{
    POSITION pos = GetHeadPosition();
    while (pos != NULL) {
        CMoveListEntry* pEntry = GetNext(pos);
        delete pEntry;
    }
    RemoveAll();
}

// Queues every creature of this list to be saved with `pArea` (the master area)
// and gives it the Jump to Area effect that sends it on again after a load. The
// name is ours; the BG2 PDB has no counterpart.
//
// 0x5170F0
void CMoveList::MarshalToArea(CGameArea* pArea)
{
    ITEM_EFFECT effect;
    CGameEffect::ClearItemEffect(&effect, CGAMEEFFECT_JUMPTOAREA);

    POSITION pos = GetHeadPosition();
    while (pos != NULL) {
        CMoveListEntry* pEntry = GetNext(pos);

        effect.dwFlags = pEntry->m_nFacing;
        effect.effectAmount = pEntry->m_nDelay;
        pEntry->m_areaResRef.GetResRef(effect.res);
        // 0x8491AA
        effect.durationType = 1;

        CGameEffect* pEffect = CGameEffect::DecodeEffect(&effect,
            pEntry->m_ptDestination,
            pEntry->m_nSpriteId,
            CPoint(-1, -1));

        CGameSprite* pSprite;
        BYTE rc;
        do {
            rc = g_pBaldurChitin->GetObjectGame()->GetObjectArray()->GetDeny(pEntry->m_nSpriteId,
                CGameObjectArray::THREAD_ASYNCH,
                reinterpret_cast<CGameObject**>(&pSprite),
                INFINITE);
        } while (rc == CGameObjectArray::SHARED || rc == CGameObjectArray::DENIED);

        if (rc == CGameObjectArray::SUCCESS) {
            pArea->field_AAA.AddTail(reinterpret_cast<int*>(pSprite->GetId()));
            pSprite->AddEffect(pEffect, CGameAIBase::EFFECT_LIST_TIMED, TRUE, FALSE);

            g_pBaldurChitin->GetObjectGame()->GetObjectArray()->ReleaseDeny(pEntry->m_nSpriteId,
                CGameObjectArray::THREAD_ASYNCH,
                INFINITE);
        }
    }
}

// 0x517210
void CMoveList::CheckLoad(CGameArea* pArea)
{
    CResRef areaResRef = pArea->m_resRef;

    POSITION pos = GetHeadPosition();
    while (pos != NULL) {
        CMoveListEntry* pNode = GetNext(pos);
        if (pNode->m_areaResRef == areaResRef) {
            CGameSprite* pSprite;

            BYTE rc;
            do {
                rc = g_pBaldurChitin->GetObjectGame()->GetObjectArray()->GetDeny(pNode->m_nSpriteId,
                    CGameObjectArray::THREAD_ASYNCH,
                    reinterpret_cast<CGameObject**>(&pSprite),
                    INFINITE);
            } while (rc == CGameObjectArray::SHARED || rc == CGameObjectArray::DENIED);

            if (rc == CGameObjectArray::SUCCESS) {
                pSprite->MoveOntoArea(pArea, pNode->m_ptDestination, pNode->m_nFacing);

                g_pBaldurChitin->GetObjectGame()->GetObjectArray()->ReleaseDeny(pNode->m_nSpriteId,
                    CGameObjectArray::THREAD_ASYNCH,
                    INFINITE);
            }
        }
    }
}

// 0x517300
void CMoveList::AIUpdate()
{
    POSITION pos = GetHeadPosition();
    while (pos != NULL) {
        POSITION posOld = pos;
        CMoveListEntry* pEntry = GetNext(pos);

        if (pEntry->m_nDelay > 0) {
            pEntry->m_nDelay--;
        }

        if (pEntry->m_nDelay > 0) {
            continue;
        }

        RemoveAt(posOld);

        CString sArea;
        pEntry->m_areaResRef.CopyToString(sArea);
        CGameArea* pArea = g_pBaldurChitin->GetObjectGame()->GetArea(sArea);
        if (pArea == NULL) {
            AddTail(pEntry);
            continue;
        }

        CGameSprite* pSprite;
        BYTE rc;
        do {
            rc = g_pBaldurChitin->GetObjectGame()->GetObjectArray()->GetDeny(pEntry->m_nSpriteId,
                CGameObjectArray::THREAD_ASYNCH,
                reinterpret_cast<CGameObject**>(&pSprite),
                INFINITE);
        } while (rc == CGameObjectArray::SHARED || rc == CGameObjectArray::DENIED);

        if (rc == CGameObjectArray::SUCCESS) {
            pSprite->MoveOntoArea(pArea, pEntry->m_ptDestination, pEntry->m_nFacing);

            g_pBaldurChitin->GetObjectGame()->GetObjectArray()->ReleaseDeny(pEntry->m_nSpriteId,
                CGameObjectArray::THREAD_ASYNCH,
                INFINITE);

            delete pEntry;
        } else {
            delete pEntry;
        }
    }
}
