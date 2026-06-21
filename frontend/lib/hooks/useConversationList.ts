import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import type {
  UseInfiniteQueryResult,
  UseMutationResult,
  InfiniteData,
} from "@tanstack/react-query";

import { deleteConversation, listConversations } from "@/lib/api/conversations";
import type { ConversationSummary, Paginated } from "@/lib/api/types";

/**
 * Loads the sidebar conversation list with cursor-free, page-number based
 * "load more" paging. Each page is the DRF envelope; `getNextPageParam` derives
 * the next 1-based page number from the presence of `next`, returning
 * `undefined` once the last page is reached so `hasNextPage` flips to false.
 */
export function useConversationList(): UseInfiniteQueryResult<
  InfiniteData<Paginated<ConversationSummary>>
> {
  return useInfiniteQuery({
    queryKey: ["conversations"],
    queryFn: ({ pageParam }) => listConversations(pageParam),
    initialPageParam: 1,
    // Optional chaining guards against a malformed/empty envelope so a bad
    // response degrades gracefully instead of crashing the render.
    getNextPageParam: (lastPage, allPages) =>
      lastPage?.next ? allPages.length + 1 : undefined,
  });
}

/** Flattens the paged envelopes into a single ordered list of summaries. */
export function flattenConversationPages(
  data: InfiniteData<Paginated<ConversationSummary>> | undefined,
): ConversationSummary[] {
  return data?.pages.flatMap((page) => page?.results ?? []) ?? [];
}

/**
 * Hard-deletes a conversation, then refreshes the sidebar list and drops the
 * deleted conversation's cached detail so a stale poll can't resurrect it
 * (issue #38).
 */
export function useDeleteConversation(): UseMutationResult<
  void,
  Error,
  string
> {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => deleteConversation(conversationId),
    onSuccess: (_data, conversationId) => {
      queryClient.invalidateQueries({ queryKey: ["conversations"] });
      queryClient.removeQueries({ queryKey: ["conversation", conversationId] });
    },
  });
}
